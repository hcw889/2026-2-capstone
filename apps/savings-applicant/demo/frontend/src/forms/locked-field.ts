/**
 * 서식 위에서 신청자가 직접 바꿀 수 없는 칸과 그 이유(2026-12-16, A1).
 *
 * 이유 없이 막힌 칸은 "체크박스가 눌리지 않는다", "글자가 입력되지 않는다"로 읽혔다. 칸을 누르거나 초점을 주면
 * 이 문구를 보여 준다. 칸이 막히는 조건 자체(자동 표시·본인인증 고정·10인 이상)는 바꾸지 않는다.
 */

export interface LockContext {
  /** 본인인증을 마쳐 성명·생년월일이 고정됐는지. */
  identityVerified: boolean
  /** 가구원 수 선택값. */
  householdSize: string
}

export const LOCK_REASONS = {
  residencePeriod: "서식 아래 '전북 연속 거주 시작일'을 넣으면 거주기간이 자동으로 표시됩니다.",
  workPeriod: "서식 아래 '현 직장 입사일'을 넣으면 근무기간이 자동으로 표시됩니다.",
  monthlyDeposit: '월 납입액은 10만 원으로 정해져 있어 자동으로 표시됩니다.',
  householdSizeCount: "가구원 수에서 '10인 이상'을 고르면 인원 수를 입력할 수 있습니다.",
  identity: '본인인증한 정보로 채워지며 고칠 수 없습니다.',
  writtenDate: '작성일은 자동으로 채워집니다.',
} as const

function group(key: string): string {
  return key.split('.')[0]
}

/** 막힌 칸이면 이유 문구, 신청자가 쓸 수 있는 칸이면 null. 서식 전체가 읽기 전용(제출 뒤)일 때는 부르지 않는다. */
export function lockReason(key: string, context: LockContext): string | null {
  const name = group(key)
  if (name === 'residencePeriod' || name === 'workPeriod' || name === 'monthlyDeposit') return LOCK_REASONS[name]
  if (key === 'householdSizeCount') return context.householdSize === '10인 이상' ? null : LOCK_REASONS.householdSizeCount
  if (key === 'name' || key === 'birth') return context.identityVerified ? LOCK_REASONS.identity : null
  if (key.startsWith('written') || key.includes('.year') || key.includes('.month') || key.includes('.day')) return LOCK_REASONS.writtenDate
  return null
}
