import type { ReactNode } from 'react'
import type { OfficerRole } from '../../api.ts'

interface Props {
  roles: OfficerRole[]
  current: string
  active?: OfficerRole | null
  disabled?: boolean
  onChange: (key: string) => void
  children?: ReactNode
}

export default function OfficerRoleBar({ roles, current, active, disabled, onChange, children }: Props) {
  return <>
    <div className="officer__roles" role="group" aria-label="역할 전환">
      {roles.map((role) => (
        <button
          key={role.key}
          type="button"
          className={role.key === current ? 'officer__role officer__role--on' : 'officer__role'}
          aria-pressed={role.key === current}
          disabled={disabled}
          onClick={() => { if (role.key !== current) onChange(role.key) }}
        >
          {role.name}
        </button>
      ))}
    </div>
    {active && <p className="officer__scope"><strong>{active.stage}</strong> · 보이는 범위: {active.scope}</p>}
    {children}
    {!!active?.notes.length && (
      <ul className="officer__notes">
        {active.notes.map((note, i) => <li key={i}>{note}</li>)}
      </ul>
    )}
  </>
}
