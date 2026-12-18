import Icon from './Icon.tsx'
import Spinner from './Spinner.tsx'
import useDelayedFlag from '../hooks/useDelayedFlag.ts'
export type SavePhase = 'idle' | 'saving' | 'saved' | 'failed'
/** 빠른 자동 저장은 알리지 않고, 미저장·실패 안내는 해결될 때까지 유지한다. */
export default function SaveStatus({ phase, dirty = false }: { phase: SavePhase; dirty?: boolean }) {
  const slow = useDelayedFlag(phase === 'saving', 600)
  if (!slow && !dirty && phase !== 'failed') return null
  return <span role="status" aria-live="polite" aria-atomic="true" className="applicant-save-status">
    {slow ? <><Spinner /> 저장 중… 이 화면에서 기다려 주세요.</>
      : phase === 'failed' ? <><Icon name="alertCircle" /> 저장을 확인하지 못했습니다. 입력은 이 화면에 남아 있습니다. 다시 저장해 주세요.</>
      : <><Icon name="info" /> 저장하지 않은 변경이 있습니다. 이동하려면 먼저 저장해 주세요.</>}
  </span>
}
