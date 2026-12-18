import { automaticStatus } from './automatic-status.ts'
import type { DocStatus } from '../../api.ts'

type Props = {
  label: string
  selected: boolean
  hideStatusIcon?: boolean
  status?: DocStatus | null
  onSelect: () => void
}

export default function ReviewDocumentButton({ label, selected, status, hideStatusIcon, onSelect }: Props) {
  const { icon, label: description, tone } = status === undefined
    ? { icon: '✎', label: '작성본', tone: 'form' }
    : automaticStatus(status)
  return (
    <button type="button" aria-pressed={selected} onClick={onSelect}
      className={`review__tab review__tab--${tone}${selected ? ' review__tab--on' : ''}`}>
      {!hideStatusIcon && <span className="review__tab-status" aria-label={description} role="img">{icon}</span>}
      {label}
    </button>
  )
}
