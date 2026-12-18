import { useEffect, useState, type ReactNode } from 'react'
import { fetchJobPosting, fetchOfficerPosting, isNotFound, type OfficerPosting } from '../../api.ts'
import { currentParams } from '../../navigation-url.ts'
import { OFFICER_HOME } from '../../officer-session.ts'
import { readSeenCounts, writeSeenCounts } from './officer-badges.ts'
import OfficerConsole from './OfficerConsole.tsx'
import ProgramOfficerWorkspace, { ProgramHeading } from './ProgramOfficerWorkspace.tsx'
import './officer.css'
import './program-workspace.css'

interface Props {
  target: number | 'builtin'
  initialPosting?: OfficerPosting
  management: (screen: ReactNode) => ReactNode
  onApplications: (posting: OfficerPosting) => void
  onBack: () => void
  onGone: () => void
}

export default function ProgramWorkspace({ target, initialPosting, management, onApplications, onBack, onGone }: Props) {
  const [posting, setPosting] = useState<OfficerPosting | null>(initialPosting ?? null)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  const [tab] = useState(() => currentParams().get('tab'))
  const jobDesk = target === 'builtin' || (posting?.builtin && tab !== 'settings' && tab !== 'info')
  useEffect(() => {
    let current = true
    const load = typeof target === 'number' ? fetchOfficerPosting(target) : fetchJobPosting()
    load.then((found) => {
      if (!current) return
      if (!found) { setError('취업지원패키지 정보를 찾을 수 없습니다.'); return }
      setPosting(found)
      setError('')
    }).catch((problem: unknown) => {
      if (!current) return
      if (target !== 'builtin' && isNotFound(problem)) { onGone(); return }
      setError('사업 정보를 불러오지 못했습니다.')
    })
    return () => { current = false }
  }, [target, attempt, onGone])

  useEffect(() => {
    if (!jobDesk || !posting) return
    document.title = `${posting.title} 담당자`
    writeSeenCounts({ ...readSeenCounts(), [posting.id]: posting.application_count })
  }, [jobDesk, posting])

  if (!posting) return <main className="pwork pwork--page">
    <p role={error ? 'alert' : 'status'}>{error || '사업 정보를 불러오고 있습니다.'}</p>
    {error && <button className="btn" onClick={() => { setError(''); setAttempt((value) => value + 1) }}>다시 시도</button>}
  </main>

  // 사업 번호가 붙은 예전 링크도 담당자 화면에서 열고 사업 관리 메뉴는 마운트하지 않는다.
  if (jobDesk) return <main className="program-officer-workspace">
    <div className="om om-workspace program-officer-workspace__top"><ProgramHeading posting={posting} /></div>
    <OfficerConsole initialBase={target === 'builtin' ? OFFICER_HOME : `/officer/programs/${target}`} />
  </main>

  return management(<ProgramOfficerWorkspace posting={posting} onBack={onBack} onApplications={onApplications} />)
}
