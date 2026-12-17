/**
 * 마이페이지 '신청 취소'의 문구와 판단. 화면(MyPage.tsx)과 node 시험이 함께 쓴다.
 *
 * 취소는 삭제가 아니다. 서버는 신청을 '취소한 신청'(status `cancelled`)으로 남기고 담당자 화면에서 숨긴다.
 * 취소할 수 있는지는 서버가 `can_cancel`로 알려 준다(작성 중·접수·보류면 참, 승인·반려 뒤나 이미 취소했으면 거짓).
 * 문구는 두배적금 신청자 화면과 같다.
 */
import type { ApplicationStatus } from '../../api.ts'

export const CANCEL_COPY = {
  heading: '신청 취소',
  guide: '담당자 결정(승인·반려) 전까지는 신청을 취소할 수 있습니다. 취소하면 되돌릴 수 없고, 이 신청은 심사하지 않습니다. 다시 신청하려면 처음부터 새로 작성해야 합니다.',
  button: '신청 취소하기',
  busy: '취소하는 중…',
  confirmTitle: '신청을 취소할까요?',
  confirmLabel: '신청 취소하기',
  back: '돌아가기',
  doneTitle: '취소한 신청입니다.',
  restart: '새로 신청하기',
  failed: '신청을 취소하지 못했습니다. 잠시 후 다시 시도해 주세요.',
} as const

/** 확인 대화상자 본문. */
export function confirmText(applicationNo: string): string {
  return `신청번호 ${applicationNo}을(를) 취소합니다. 취소하면 되돌릴 수 없고, 이 신청은 심사하지 않습니다. 다시 신청하려면 처음부터 새로 작성해야 합니다.`
}

/** 취소한 신청의 안내. 일시를 모르면(예전 응답) 일시 없이 말한다. */
export function cancelledText(cancelledAt: string | null | undefined, format: (value: string) => string): string {
  return `${cancelledAt ? `${format(cancelledAt)}에 ` : ''}신청을 취소했습니다. 이 신청은 심사하지 않습니다.`
}

type CancelView = Pick<ApplicationStatus, 'status' | 'can_cancel'>

export function isCancelled(status: CancelView | null | undefined): boolean {
  return status?.status === 'cancelled'
}

/** 취소 칸을 보일지. 서버가 `can_cancel: true`라고 할 때만 보인다(칸이 없는 예전 응답이면 보이지 않는다). */
export function canCancel(status: CancelView | null | undefined): boolean {
  return status?.can_cancel === true && !isCancelled(status)
}

/** 더 바뀌지 않아 마이페이지가 주기적으로 다시 읽지 않아도 되는 상태. */
export function settledStatus(status: string): boolean {
  return status === 'draft' || status === 'decided' || status === 'cancelled'
}
