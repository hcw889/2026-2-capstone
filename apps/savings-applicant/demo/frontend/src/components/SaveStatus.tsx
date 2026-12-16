import Icon from './Icon.tsx'
import Spinner from './Spinner.tsx'
import { saveStatusView, type SavePhase } from '../lib/save-status.ts'

export type { SavePhase }

/** Acknowledged server writes only. Dirty consents take precedence over earlier successes. */
export default function SaveStatus({ phase, dirty = false, savedAt = null }: { phase: SavePhase; dirty?: boolean; savedAt?: Date | null }) {
  const { tone, text } = saveStatusView({ phase, dirty, savedAt })
  return <span role="status" aria-live="polite" aria-atomic="true" className={`applicant-save-status applicant-save-status--${tone}`}>
    {tone === 'saving' ? <Spinner /> : tone === 'failed' ? <Icon name="alertCircle" /> : tone === 'saved' ? <Icon name="checkCircle" /> : <Icon name="info" />}
    {' '}{text}
  </span>
}
