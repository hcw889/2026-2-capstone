/**
 * 서식 작성 단계의 저장 상태 문구. 서버가 확인한 쓰기만 '저장됨'으로 보인다.
 * 2026-12-16(A2): 글자·답·동의를 모두 입력 즉시 저장하므로 마지막 저장 시각을 함께 보인다.
 */

export type SavePhase = 'idle' | 'saving' | 'saved' | 'failed'
export type SaveTone = 'saving' | 'failed' | 'dirty' | 'saved' | 'idle'

export interface SaveStatusInput {
  phase: SavePhase
  /** 아직 서버가 받지 않은 동의·서명 변경이 있는지. */
  dirty: boolean
  /** 마지막으로 서버 저장이 끝난 때. */
  savedAt: Date | null
}

/** 한국 시간 HH:MM. */
export function clockText(at: Date): string {
  return new Intl.DateTimeFormat('ko-KR', { timeZone: 'Asia/Seoul', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).format(at)
}

export function saveStatusView({ phase, dirty, savedAt }: SaveStatusInput): { tone: SaveTone; text: string } {
  if (phase === 'saving') return { tone: 'saving', text: '저장 중…' }
  if (phase === 'failed') return { tone: 'failed', text: '저장하지 못했습니다. 입력은 이 화면에 남아 있습니다. 다시 저장해 주세요.' }
  if (dirty) return { tone: 'dirty', text: '아직 저장하지 않은 변경이 있습니다.' }
  if (phase === 'saved' && savedAt) return { tone: 'saved', text: `저장됨 ${clockText(savedAt)}` }
  if (phase === 'saved') return { tone: 'saved', text: '저장됨' }
  return { tone: 'idle', text: '입력한 내용은 자동으로 저장됩니다.' }
}
