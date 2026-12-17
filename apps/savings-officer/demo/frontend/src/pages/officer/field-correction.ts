import type { OfficerFieldCorrection } from '../../api.ts'
import { HttpError } from '../../lib/http-error.ts'

/** 한 칸에 넣을 수 있는 글자 수. 백엔드 officer_corrections.MAX_VALUE_LENGTH와 같다. */
export const MAX_CORRECTION_LENGTH = 200

/** 앞뒤 공백·줄바꿈을 지우고 연속 공백을 한 칸으로. 백엔드도 같은 방식으로 저장한다. */
export function normalizeCorrection(value: string): string {
  return value.split(/\s+/).filter(Boolean).join(' ')
}

/** 저장 전 확인. 통과하면 null. current는 지금 화면 값(고친 값이 없으면 판독값)이다. */
export function correctionInputError(value: string, current: string): string | null {
  const next = normalizeCorrection(value)
  if (!next) return '고친 값을 입력해 주세요.'
  if (next.length > MAX_CORRECTION_LENGTH) return `${MAX_CORRECTION_LENGTH}자까지 입력할 수 있습니다.`
  if (next === normalizeCorrection(current)) return '바뀐 내용이 없습니다.'
  return null
}

/** 입력란 처음 값: 고친 값이 있으면 그 값, 없으면 글자로 읽은 판독값(못 읽었으면 빈칸). */
export function correctionStartValue(raw: unknown, correction: OfficerFieldCorrection | undefined): string {
  if (correction) return correction.value
  if (typeof raw === 'string') return raw
  if (typeof raw === 'number' && Number.isFinite(raw)) return String(raw)
  return ''
}

/** '시군 담당자 · 2026.12.17 19:30' — 누가(역할)·언제 고쳤는지. 없는 부분은 뺀다. */
export function correctionMeta(correction: OfficerFieldCorrection): string {
  const match = correction.at ? /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(correction.at) : null
  const when = match ? `${match[1]}.${match[2]}.${match[3]} ${match[4]}:${match[5]}` : ''
  const name = correction.role_name?.trim()
  const who = name ? (name.endsWith('담당자') ? name : `${name} 담당자`) : (correction.role ?? '')
  return [who, when].filter(Boolean).join(' · ')
}

/** 저장 실패 안내. 서버 본문은 보이지 않으므로 상태 코드로 고른다. 실패해도 입력값은 유지한다. */
export function correctionError(error: unknown): string {
  if (error instanceof HttpError) {
    if (error.status === 409 && error.code === 'REVIEW_REVISION_CONFLICT') return '다른 변경과 충돌했습니다 (409). 입력값은 유지됩니다. 화면을 다시 불러온 뒤 저장해 주세요.'
    if (error.status === 409) return '이 신청의 판독값을 더 고칠 수 없습니다 (409).'
    if (error.status === 428) return '최신 심사 버전이 필요합니다 (428). 화면을 다시 불러온 뒤 저장해 주세요.'
    if (error.status === 401) return '담당자 세션이 만료되었습니다. 다시 로그인해 주세요.'
    if (error.status === 404) return '이 신청의 서류를 찾을 수 없습니다 (404). 화면을 다시 불러와 주세요.'
    if (error.status === 400 || error.status === 422) return `이 칸은 이 값으로 고칠 수 없습니다 (${error.status}). 값을 확인해 주세요.`
    return `판독값 수정을 저장하지 못했습니다 (${error.status}). 입력값은 유지됩니다.`
  }
  if (error instanceof Error && (error.name === 'TimeoutError' || error.name === 'AbortError')) {
    return '응답 시간이 초과되어 저장 결과를 확인하지 못했습니다. 화면을 다시 불러와 확인해 주세요.'
  }
  if (error instanceof Error && error.message) return error.message
  return '서버에 연결하지 못했습니다. 연결을 확인한 뒤 다시 시도해 주세요.'
}
