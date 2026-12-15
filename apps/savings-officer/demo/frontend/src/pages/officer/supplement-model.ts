import type { OfficerSupplement, SupplementPolicy, SupplementSlot } from '../../api.ts'
import { HttpError } from '../../lib/http-error.ts'

/**
 * 두배적금 보완 요청(묶음 B1)의 화면 규칙. 상태 계산은 서버(rules/supplement.py)가 하고,
 * 여기서는 보이는 글자와 입력 확인만 한다. 서버와 같은 한도를 미리 확인해 400을 피한다.
 */
export const MAX_SUPPLEMENT_TARGETS = 10
export const MAX_SUPPLEMENT_REASON = 300

export interface SupplementPick { checked: boolean; reason: string }
export type SupplementPicks = Record<string, SupplementPick>

export function emptyPicks(slots: readonly SupplementSlot[]): SupplementPicks {
  return Object.fromEntries(slots.map((slot) => [slot.slot_key, { checked: false, reason: '' }]))
}

/** 고른 서류만 서버 요청 모양으로. 사유는 앞뒤 공백을 지운다. 순서는 서류 칸 순서를 따른다. */
export function supplementTargets(slots: readonly SupplementSlot[], picks: SupplementPicks): { slot_key: string; reason: string }[] {
  return slots.filter((slot) => picks[slot.slot_key]?.checked)
    .map((slot) => ({ slot_key: slot.slot_key, reason: (picks[slot.slot_key]?.reason ?? '').trim() }))
}

/** 보내기 전 확인. 문제가 없으면 null. */
export function supplementDraftError(slots: readonly SupplementSlot[], picks: SupplementPicks): string | null {
  const targets = supplementTargets(slots, picks)
  if (!targets.length) return '보완할 서류를 하나 이상 골라 주세요.'
  if (targets.length > MAX_SUPPLEMENT_TARGETS) return `한 번에 ${MAX_SUPPLEMENT_TARGETS}개 서류까지 요청할 수 있습니다.`
  const label = (key: string) => slots.find((slot) => slot.slot_key === key)?.label ?? key
  const blank = targets.find((target) => !target.reason)
  if (blank) return `${label(blank.slot_key)}의 보완 사유를 적어 주세요.`
  const long = targets.find((target) => target.reason.length > MAX_SUPPLEMENT_REASON)
  if (long) return `${label(long.slot_key)}의 사유는 ${MAX_SUPPLEMENT_REASON}자 이내로 적어 주세요.`
  return null
}

/** 'YYYY-MM-DDTHH:MM…' → 'YYYY-MM-DD HH:MM'. */
export function minuteText(value: string | null | undefined): string {
  const match = /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})/.exec(value ?? '')
  return match ? `${match[1]} ${match[2]}` : ''
}

function pad(value: number): string { return String(value).padStart(2, '0') }

/** 지금 요청하면 붙을 기한(브라우저 시각 기준 미리보기). 실제 기한은 서버가 정한다. */
export function deadlinePreview(days: number, now: Date = new Date()): string {
  const at = new Date(now.getTime() + days * 86_400_000)
  return `${at.getFullYear()}-${pad(at.getMonth() + 1)}-${pad(at.getDate())} ${pad(at.getHours())}:${pad(at.getMinutes())}`
}

function note(daysNote: string | null | undefined): string {
  return daysNote ? `, ${daysNote}` : ''
}

/** 최종 판정 칸의 보완 상태 한 줄. 정책이 꺼져 있으면 null(기존 '보완 요청이 없는 사업' 경고를 보인다). */
export function supplementStatusText(supplement: OfficerSupplement | null | undefined, policy: SupplementPolicy | undefined): string | null {
  if (!policy?.allowed) return null
  if (!supplement?.state) return `보완 요청 가능 사업입니다. 요청하면 ${policy.days ?? '-'}일 안에 보완해야 합니다(${policy.trigger === 'officer' ? '담당자 요청 때 시작' : '접수 때 시작'}${note(policy.days_note)}).`
  const deadline = minuteText(supplement.deadline)
  if (supplement.state === 'open') return `보완 요청 중 · D-${supplement.days_left} (${deadline}까지${note(supplement.days_note)})`
  if (supplement.state === 'expired') return `보완 기한 지남 (${deadline}까지)`
  return `보완 제출됨 (${minuteText(supplement.submitted_at)})`
}

/** 보완 요청 실패 안내. 응답 뒤에 쓰기가 끝났을 수도 있으니 성공으로 말하지 않는다. */
export function supplementRequestError(error: unknown): string {
  if (error instanceof HttpError) {
    if (error.status === 409 && error.code === 'SUPPLEMENT_ALREADY_OPEN') return '이미 진행 중인 보완 요청이 있습니다 (409). 최신 상태를 확인해 주세요.'
    if (error.status === 409 && error.code === 'SUPPLEMENT_AFTER_DECISION') return '승인·반려한 신청에는 보완을 요청할 수 없습니다 (409).'
    if (error.status === 409 && error.code === 'SUPPLEMENT_NOT_ALLOWED') return '이 신청의 심사 기준에는 보완 요청이 없습니다 (409).'
    if (error.status === 409) return '다른 변경과 충돌해 요청하지 않았습니다 (409). 최신 상태를 확인한 뒤 다시 요청해 주세요.'
    if (error.status === 428) return '최신 심사 버전이 필요합니다 (428). 최신 상태를 확인해 주세요.'
    if (error.status === 403) return '이 역할에서는 보완을 요청할 수 없습니다 (403).'
    if (error.status === 400 || error.status === 422) return `보완 대상과 사유를 확인해 주세요 (${error.status}).`
    if (error.status === 401) return '담당자 세션이 만료되었습니다. 다시 로그인해 주세요.'
    return `보완 요청 결과를 확인하지 못했습니다 (${error.status}). 최신 상태를 확인해 주세요.`
  }
  if (error instanceof Error && (error.name === 'TimeoutError' || error.name === 'AbortError')) {
    return '응답 시간이 초과되어 요청 결과를 확인하지 못했습니다. 최신 상태를 확인해 주세요.'
  }
  return error instanceof Error && error.message ? error.message : '서버에 연결하지 못했습니다. 연결을 확인한 뒤 다시 시도해 주세요.'
}
