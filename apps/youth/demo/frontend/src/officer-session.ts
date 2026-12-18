export const OFFICER_HOME = '/officer'
export const PROGRAMS_HOME = '/officer/programs'
export const PROGRAMS_TITLE = '전북청년허브센터 사업 관리'

export function officerDestinationPath({ pathname, search }: Pick<Location, 'pathname' | 'search'>) {
  return pathname === '/officer/login' ? officerReturnPath(new URLSearchParams(search).get('returnTo')) : pathname
}

export function officerRoute(path: string) {
  if (/^\/officer\/programs\/new\/?$/.test(path)) return { screen: 'new' } as const
  const workspace = /^\/officer\/programs\/([1-9]\d*)(?:\/.*)?$/.exec(path)
  if (workspace) return { screen: 'workspace', target: Number(workspace[1]) } as const
  if (/^\/officer\/programs(?:\/.*)?$/.test(path)) return { screen: 'list' } as const
  return { screen: 'workspace', target: 'builtin' } as const
}

export function officerHome(path: string) {
  return path === PROGRAMS_HOME || path.startsWith(PROGRAMS_HOME + '/') ? PROGRAMS_HOME : OFFICER_HOME
}

/** Officer requests return to their original route after a session expires. */
export function officerSessionResponse(path: string, response: Pick<Response, 'status'>): void {
  if (typeof window === 'undefined' || !path.startsWith('/api/officer/') || path.endsWith('/login')) return
  if (response.status === 401) window.dispatchEvent(new Event('officer-session-expired'))
}

export function officerReturnPath(value: string | null): string {
  return value && /^\/officer(?:\/|\?|$)/.test(value) && !value.startsWith('/officer/login') ? value : OFFICER_HOME
}

export function officerLoginUrl(path: string): string {
  return `/officer/login?returnTo=${encodeURIComponent(officerReturnPath(path))}`
}
