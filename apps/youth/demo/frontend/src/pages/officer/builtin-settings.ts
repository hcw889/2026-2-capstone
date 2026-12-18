import type { OfficerPosting } from '../../api.ts'

export type BuiltinSettings = Pick<OfficerPosting, 'apply_start' | 'apply_end' | 'guidance_text'>

export function changedSettings(saved: BuiltinSettings, draft: BuiltinSettings) {
  const patch: Partial<BuiltinSettings> = {}
  for (const key of ['apply_start', 'apply_end', 'guidance_text'] as const) {
    if (draft[key] !== saved[key]) patch[key] = draft[key]
  }
  return patch
}

export function periodError({ apply_start, apply_end }: BuiltinSettings) {
  if (!apply_start || !apply_end) return '신청 시작일과 종료일을 모두 입력해 주세요.'
  return apply_start > apply_end ? '신청 종료일은 시작일과 같거나 그 이후여야 합니다.' : ''
}
