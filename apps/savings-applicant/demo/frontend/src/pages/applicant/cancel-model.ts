/**
 * 마이페이지 '신청 취소'(12-17)의 문구와 판단. 화면(MyPage)과 시험이 같은 값을 쓴다.
 *
 * 취소할 수 있는지는 서버가 정한다(`can_cancel`: 담당자가 승인·반려를 저장하기 전까지). 취소한 신청은
 * `status === 'cancelled'`와 `cancelled_at`으로 안다. 취소해도 신청은 지워지지 않고, 담당자 화면에서 빠진다.
 * 같은 사람이 다시 본인인증하면 새 신청이 만들어진다.
 */
import type { ApplicationStatus } from '../../api.ts'
import { formatDateTime } from '../../lib/format.ts'

export const CANCEL_SECTION_TITLE = '신청 취소'
export const CANCEL_GUIDE =
  '담당자 결정(승인·반려) 전까지는 신청을 취소할 수 있습니다. 취소하면 되돌릴 수 없고, 이 신청은 심사하지 않습니다. 다시 신청하려면 처음부터 새로 작성해야 합니다.'
export const CANCEL_BUTTON = '신청 취소하기'
export const CANCEL_BUSY = '취소하는 중…'
export const CANCEL_DIALOG_TITLE = '신청을 취소할까요?'
export const CANCEL_KEEP = '돌아가기'
export const CANCELLED_TITLE = '취소한 신청입니다.'
export const RESTART_BUTTON = '새로 신청하기'
export const CANCEL_ERROR_COPY = '신청을 취소하지 못했습니다. 잠시 후 다시 시도해 주세요.'

type StatusView = Pick<ApplicationStatus, 'status'> & Partial<Pick<ApplicationStatus, 'can_cancel'>>

/** 확인 대화상자의 본문. 어느 신청을 취소하는지 번호로 알린다. */
export function cancelDialogText(applicationNo: string): string {
  return `신청번호 ${applicationNo}을(를) 취소합니다. 취소하면 되돌릴 수 없고, 이 신청은 심사하지 않습니다. 다시 신청하려면 처음부터 새로 작성해야 합니다.`
}

export function isCancelled(status: StatusView | null | undefined): boolean {
  return status?.status === 'cancelled'
}

/** 취소 버튼을 보일지. 서버가 허락한 때만(예전 응답처럼 값이 없으면 보이지 않는다). */
export function canCancel(status: StatusView | null | undefined): boolean {
  return !!status && status.can_cancel === true && !isCancelled(status)
}

/** 취소한 신청의 안내 문장. 시각이 없으면 시각 없이 쓴다. */
export function cancelledText(cancelledAt: string | null | undefined): string {
  const when = cancelledAt ? `${formatDateTime(cancelledAt)}에 ` : ''
  return `${when}신청을 취소했습니다. 이 신청은 심사하지 않습니다.`
}
