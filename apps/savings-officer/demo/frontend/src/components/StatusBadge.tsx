import { automaticStatus } from '../pages/officer/automatic-status.ts'
import type { DocStatus } from '../api.ts'

export default function StatusBadge({ status }: { status: DocStatus }) {
  const presentation = automaticStatus(status)
  return <span className={`status-badge status-badge--${presentation.tone}`} role="status">
    <span aria-hidden="true">{presentation.icon}</span><span>{presentation.label}</span>
  </span>
}
