import { confirmOfficerLeave } from './review-navigation.ts'
/** /officer는 취업패키지 담당자 전용, /officer/programs는 사업 등록·관리 화면이다. */
import { useCallback, useEffect, useState, type ReactNode } from 'react'

import type { OfficerPosting } from '../../api.ts'
import { routeUrl } from '../../navigation-url.ts'
import { PROGRAMS_HOME, officerRoute } from '../../officer-session.ts'
import NewProgram from './OneShotNewProgram.tsx'
import ProgramList from './ProgramList.tsx'
import ProgramWorkspace from './ProgramWorkspace.tsx'
import OfficerSession from './OfficerSession.tsx'
import OfficerShell from './OfficerShell.tsx'
import type { OfficerTab } from './officer-shell-context.ts'

type Route =
  | { screen: 'list' }
  | { screen: 'new' }
  | { screen: 'workspace'; target: number | 'builtin'; posting?: OfficerPosting; nonce?: number }

function OfficerScreens({ headerHost }: { headerHost: HTMLElement | null }) {
  const [route, setRoute] = useState<Route>(() => officerRoute(window.location.pathname))

  useEffect(() => {
    if (route.screen === 'list') routeUrl(PROGRAMS_HOME, {}, true)
  }, [route])

  const go = useCallback((next: Route, path: string, replace = false) => {
    if (!confirmOfficerLeave()) return
    routeUrl(path, {}, replace)
    setRoute(next)
    window.scrollTo({ top: 0 })
  }, [])

  const toList = useCallback(() => go({ screen: 'list' }, PROGRAMS_HOME), [go])
  /** 지운 사업의 주소는 방문 기록에 남기지 않는다. */
  const replaceWithList = useCallback(() => go({ screen: 'list' }, PROGRAMS_HOME, true), [go])

  const toNew = useCallback(() => go({ screen: 'new' }, '/officer/programs/new'), [go])
  /** 사이드바에서 사업의 탭으로 간다. 같은 사업이어도 작업 공간을 새로 올려 주소의 탭을 다시 읽게 한다. */
  const openProgramTab = useCallback((posting: OfficerPosting, tab: OfficerTab = 'applications') => {
    if (!confirmOfficerLeave()) return
    const path = `/officer/programs/${posting.id}`
    routeUrl(path, tab === 'applications' ? {} : { tab })
    setRoute({ screen: 'workspace', target: posting.id, posting, nonce: Date.now() })
    window.scrollTo({ top: 0 })
  }, [])

  const management = (screen: ReactNode) => (
    <OfficerShell headerHost={headerHost} onList={toList} onNew={toNew} onProgram={openProgramTab}>{screen}</OfficerShell>
  )
  let screen: ReactNode
  if (route.screen === 'new') {
    screen = <NewProgram
      onCancel={toList}
      onCreated={(posting) => { go(
        { screen: 'workspace', target: posting.id, posting }, `/officer/programs/${posting.id}`, true,
      ); routeUrl(`/officer/programs/${posting.id}`, { tab: 'settings' }, true) }}
    />
  } else if (route.screen === 'workspace') {
    return <ProgramWorkspace
      key={`${route.target}:${route.nonce ?? 0}`}
      target={route.target}
      initialPosting={route.posting}
      management={management}
      onApplications={openProgramTab}
      onBack={toList}
      onGone={replaceWithList}
    />
  } else {
    screen = <ProgramList onNew={toNew} onOpen={openProgramTab} />
  }

  return management(screen)
}

export default function OfficerApp({ headerHost = null }: { headerHost?: HTMLElement | null }) {
  return <OfficerSession headerHost={headerHost}><OfficerScreens headerHost={headerHost} /></OfficerSession>
}
