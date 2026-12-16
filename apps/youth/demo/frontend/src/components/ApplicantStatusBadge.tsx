import type { ApplicantDocStatus } from '../api.ts'
import Icon, { type IconName } from './Icon.tsx'
const PRESENTATION: Record<ApplicantDocStatus, {label: string; icon: IconName; tone: string}> = {
  UPLOADED: { label: '업로드됨', icon: 'file', tone: 'badge--neutral' },
  REUPLOAD_REQUIRED: { label: '다시 올려 주세요', icon: 'refresh', tone: 'badge--solid badge--danger' },
}
export default function ApplicantStatusBadge({status}: {status: ApplicantDocStatus}) {
  const item = PRESENTATION[status]
  return <span className={`badge ${item.tone}`}><Icon name={item.icon} size={16} />{item.label}</span>
}
