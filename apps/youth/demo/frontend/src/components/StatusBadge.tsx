import { automaticStatus } from '../pages/officer/automatic-status.ts'
import type { DocStatus } from '../api.ts'

/** 담당자 화면 전용. 신청자 화면은 ApplicantStatusBadge를 쓴다. */
export default function StatusBadge({
  status,
  compact = false,
}: {
  status: DocStatus
  compact?: boolean
}) {
  const presentation = automaticStatus(status)
  return (
    <span className={`status-badge status-badge--${presentation.tone}${compact ? ' status-badge--compact' : ''}`} role="status">
      <span className="status-badge__icon" aria-hidden="true">{presentation.icon}</span>
      <span>{presentation.label}</span>
    </span>
  )
}
