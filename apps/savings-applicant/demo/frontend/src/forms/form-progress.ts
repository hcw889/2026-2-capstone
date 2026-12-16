/**
 * 편집 중인 서식의 '작성 완료' 안내를 보일지 정한다.
 *
 * 필수 칸이 다 채워져도 서식을 저절로 바꾸지 않는다(2026-12-16, A1). 글자 칸은 한 글자만 있어도 채운 것으로 보므로,
 * 필수 목록의 마지막 칸(예금주)에 첫 글자를 치는 순간 다음 서식으로 넘어가 나머지 입력이 사라졌다.
 * 이 함수는 화면에 보일 안내만 돌려주고, 서식 이동은 신청자가 버튼을 눌렀을 때만 일어난다.
 */

export interface CompletionInput {
  formNo: string
  /** 서식 목록 순서(공개 번호 순). */
  formNos: readonly string[]
  mode: 'edit' | 'preview'
  readOnly: boolean
  /** 종이(스캔본) 제출을 고른 서식. */
  paper: boolean
  /** 남은 필수 항목 수. */
  remaining: number
}

export type Completion =
  | { kind: 'hidden' }
  /** `next`가 null이면 마지막 서식이다(다음은 서류 제출 단계). */
  | { kind: 'complete'; next: string | null }

export function formCompletion(input: CompletionInput): Completion {
  if (input.mode !== 'edit' || input.readOnly || input.paper || input.remaining > 0) return { kind: 'hidden' }
  const index = input.formNos.indexOf(input.formNo)
  if (index < 0) return { kind: 'hidden' }
  return { kind: 'complete', next: input.formNos[index + 1] ?? null }
}
