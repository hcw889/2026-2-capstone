import type { ApplicationFormGroup } from '../../api.ts'

/** 신청서 입력 내용(B2)에서 값이 없는 칸의 표기. */
export const EMPTY_INPUT = '입력 없음'

export interface FormInputLine {
  key: string
  label: string
  text: string
  empty: boolean
}

export interface FormInputSection {
  key: string
  label: string
  lines: FormInputLine[]
  /** 값이 있는 칸 수. 0이면 묶음 제목 옆에 '입력 없음'을 붙인다. */
  filled: number
}

/** 응답의 묶음을 화면 줄로 바꾼다. 값은 백엔드가 정리한 글자 그대로 쓰고 새로 판단하지 않는다. */
export function formInputSections(groups: readonly ApplicationFormGroup[] | null | undefined): FormInputSection[] {
  return (groups ?? []).map((group) => {
    const lines = group.rows.map((row) => {
      const text = typeof row.value === 'string' ? row.value.trim() : ''
      return { key: row.key, label: row.label, text: text || EMPTY_INPUT, empty: !text }
    })
    return { key: group.key, label: group.label, lines, filled: lines.filter((line) => !line.empty).length }
  })
}
