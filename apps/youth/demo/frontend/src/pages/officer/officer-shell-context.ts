import { createContext, type RefObject } from 'react'

const PROGRAM_TABS = [['applications', '신청 목록'], ['settings', '사업 설정'], ['info', '사업 정보']] as const
export type OfficerTab = typeof PROGRAM_TABS[number][0]

/** 취업패키지 심사는 /officer 전용이다. 관리 화면에서는 공고와 집계만 다룬다. */
export function programTabs(builtin: boolean) {
  return PROGRAM_TABS.filter(([key]) => !builtin || key !== 'applications')
}

export function programTab(builtin: boolean, requested: string | null): OfficerTab {
  if (requested === 'settings' || requested === 'info') return requested
  return builtin ? 'info' : 'applications'
}

export type OfficerShellLocation = 'list' | 'new' | OfficerTab

/** 지금 화면이 사이드바에 알리는 값. 이동 함수는 매번 바뀌므로 ref로 넘긴다. */
export interface OfficerShellNav {
  postingId?: number
  current?: OfficerShellLocation
  /** 참이면 사이드바 이동을 막는다(저장 안 한 수정, 처리 중 등). */
  disabled: boolean
  handlers: RefObject<{ onList?: () => void; onTab?: (tab: OfficerTab) => void }>
}

export const OfficerShellContext = createContext<((nav: OfficerShellNav | null) => void) | null>(null)
