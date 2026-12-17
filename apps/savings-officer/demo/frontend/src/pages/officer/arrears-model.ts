import type { RoleKey } from '../../api.ts'

/**
 * 적립금 납입 확인(묶음 B4)의 화면 규칙과 응답 형식. 판정은 서버(`api/arrears.py`, `rules/arrears.py`)가 하고,
 * 화면은 받은 결과를 보이고 거르기만 한다. 역할은 화면 범위일 뿐 계정별 권한이 아니다(서버가 다시 확인한다).
 */
export const ARREARS_ROLES: readonly RoleKey[] = ['city', 'province']
export const ARREARS_PATH = '/officer/arrears'
/** 파일 고르기 창에 보일 형식. 실제 형식은 서버가 파일 내용으로 가린다(이름으로 판정하지 않는다). */
export const ARREARS_ACCEPT = '.xlsx,.csv'
export const DEFAULT_SHEET_NAME = '적립금_납입확인.xlsx'

export type ArrearsStatus = 'unpaid' | 'amount_mismatch' | 'needs_review' | 'paid'
export type ArrearsFilter = ArrearsStatus | 'all'
export const STATUS_ORDER: readonly ArrearsStatus[] = ['unpaid', 'amount_mismatch', 'needs_review', 'paid']
export const STATUS_LABELS: Record<ArrearsStatus, string> = {
  unpaid: '미납', amount_mismatch: '금액 차이', needs_review: '확인 필요', paid: '납입',
}

export interface ArrearsRules {
  monthly_amount: number
  due_days: { day: number; label: string }[]
  default_due_day: number
  regions: string[]
  accepted: string[]
  in_development: string[]
  max_bytes: number
}
export interface ArrearsDeposit {
  row: number
  date: string | null
  amount: number | null
  name: string
  account_tail: string
  counted?: boolean
  period?: 'in' | 'after_due' | 'other_month'
}
export interface ArrearsParticipant {
  status: ArrearsStatus
  status_label: string
  row: number
  name: string
  birth: string | null
  region: string | null
  town: string
  roster_no: string
  paid: number
  difference: number
  match: string | null
  match_label: string
  deposits: ArrearsDeposit[]
  notes: string[]
}
export interface ArrearsUnmatched extends ArrearsDeposit { reason: string }
export interface ArrearsSummary extends Record<ArrearsStatus, number> { unmatched_deposits: number; total: number }
export interface ArrearsResult {
  month: string
  due_day: number
  period: { from: string; to: string }
  monthly_amount: number
  scope: { role: RoleKey; role_name: string; region: string | null }
  roster: { format: string; encoding: string | null; rows: number; in_scope: number; columns: Record<string, string>; header_row: number }
  deposits: {
    format: string; encoding: string | null; rows: number; counted: number; after_due: number; other_month: number
    withdrawals: number; not_deposit: number; summary_rows: number; unreadable: number; out_of_scope: number
    columns: Record<string, string>; header_row: number
  }
  summary: ArrearsSummary
  warnings: string[]
  assumptions: string[]
  participants: ArrearsParticipant[]
  unmatched: ArrearsUnmatched[]
  sheet: { filename: string; xlsx_base64: string }
}

export function canUseArrears(role: RoleKey): boolean {
  return ARREARS_ROLES.includes(role)
}

export function isArrearsPath(pathname: string): boolean {
  return pathname.replace(/\/+$/, '') === ARREARS_PATH
}

export function arrearsUrl(mock: boolean): string {
  return mock ? `${ARREARS_PATH}?mock=1` : ARREARS_PATH
}

/** 기본 대상 월: 이 기기의 오늘 날짜가 속한 달('YYYY-MM'). */
export function defaultMonth(now: Date): string {
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`
}

export function monthOk(value: string): boolean {
  return /^(20[2-9]\d|2100)-(0[1-9]|1[0-2])$/.test(value)
}

export function formatWon(amount: number): string {
  return `${amount.toLocaleString('ko-KR')}원`
}

/** 월 납입액과 차이: 부족은 '-', 초과는 '+'. 0이면 '0원'. */
export function formatDifference(difference: number): string {
  if (difference === 0) return '0원'
  return `${difference > 0 ? '+' : '-'}${Math.abs(difference).toLocaleString('ko-KR')}원`
}

/** '2026-12-03' → '12월 3일'. 날짜가 없으면 '날짜 없음'. */
export function formatDay(value: string | null): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value ?? '')
  return match ? `${Number(match[2])}월 ${Number(match[3])}일` : '날짜 없음'
}

export function filterParticipants<T extends { status: ArrearsStatus }>(rows: readonly T[], filter: ArrearsFilter): T[] {
  return filter === 'all' ? [...rows] : rows.filter(row => row.status === filter)
}

export function summaryLine(summary: ArrearsSummary): string {
  return STATUS_ORDER.map(status => `${STATUS_LABELS[status]} ${summary[status]}`).join(' · ')
}

/** 파일 이름으로 판정하지 않는다. 고른 파일이 사진·PDF로 보이면 미리 알려 주는 안내일 뿐이다(서버가 내용으로 다시 가린다). */
export function looksInDevelopment(fileName: string): boolean {
  return /\.(pdf|jpe?g|png|heic|webp|gif|bmp|tiff?)$/i.test(fileName)
}

/** 서버가 준 파일 이름에서 경로·금지 문자를 지운다. xlsx가 아니면 기본 이름. */
export function arrearsFileName(name: string | null | undefined): string {
  const cleaned = (name ?? '').replace(/[\\/:*?"<>|]/g, '_').trim()
  return cleaned.toLowerCase().endsWith('.xlsx') ? cleaned : DEFAULT_SHEET_NAME
}

/** base64 글자 → 바이트. 결과 표(xlsx)는 대조 응답에 함께 온다(서버에 남기지 않으므로 다시 받을 곳이 없다). */
export function base64Bytes(text: string): Uint8Array<ArrayBuffer> {
  const binary = atob(text)
  const bytes = new Uint8Array(binary.length)
  for (let index = 0; index < binary.length; index += 1) bytes[index] = binary.charCodeAt(index)
  return bytes
}
