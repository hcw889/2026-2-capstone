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
/** 입금 파일 종류: 거래 내역(입금마다 한 줄, 명부 필요) · 적립금 내역 확인서(사람마다 한 줄, 명부 선택). 서버가 내용으로 가린다. */
export type ArrearsKind = 'transactions' | 'confirmation'
export type ArrearsPeriod = 'in' | 'after_due' | 'other_month' | 'before_month' | 'after_month' | 'no_date'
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
  deposit_kinds?: { key: ArrearsKind; label: string; roster_required: boolean }[]
}
export interface ArrearsDeposit {
  row: number
  date: string | null
  amount: number | null
  name: string
  account_tail: string
  counted?: boolean
  period?: ArrearsPeriod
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
  /** 적립금 내역 확인서로 대조했을 때만: 확인서의 선정연도·납입횟수·최종납입일·납입금액 그대로. */
  cohort?: string | null
  count?: number | null
  last_date?: string | null
  amount?: number | null
}
export interface ArrearsUnmatched extends ArrearsDeposit { reason: string }
export interface ArrearsSummary extends Record<ArrearsStatus, number> { unmatched_deposits: number; total: number }
export interface ArrearsResult {
  /** 없으면 거래 내역(12-17 밤 전 응답). */
  kind?: ArrearsKind
  month: string
  due_day: number
  period: { from: string; to: string }
  monthly_amount: number
  scope: { role: RoleKey; role_name: string; region: string | null }
  /** 확인서만 올렸으면 null(확인서의 사람이 곧 명단). */
  roster: { format: string; encoding: string | null; rows: number; in_scope: number; columns: Record<string, string>; header_row: number } | null
  deposits: {
    kind?: ArrearsKind
    before_month?: number; after_month?: number; no_date?: number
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

/** 확인서(사람마다 한 줄)로 대조한 결과인가. kind가 없는 응답은 거래 내역이다. */
export function isConfirmation(result: Pick<ArrearsResult, 'kind'>): boolean {
  return result.kind === 'confirmation'
}

/**
 * 대조할 수 있는가: 대상 월, 입금 파일(거래 내역 또는 적립금 내역 확인서), 시군 역할이면 시군. 명부는 고르지 않아도 된다
 * (확인서는 명부 없이 대조하고, 거래 내역인데 명부가 없으면 서버가 안내 문장으로 알려 준다).
 */
export function arrearsReady(input: { month: string; deposits: File | null; role: RoleKey; region: string }): boolean {
  return monthOk(input.month) && input.deposits !== null && (input.role !== 'city' || input.region !== '')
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

/** 납입횟수 → '8회'. 없으면 '—'. */
export function formatCount(count: number | null | undefined): string {
  return typeof count === 'number' ? `${count}회` : '—'
}

/** '2026-12-15' → '2026.12.15'. 최종납입일은 다른 달·해일 수 있어 연도까지 보인다. 없으면 '날짜 없음'. */
export function formatFullDay(value: string | null | undefined): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value ?? '')
  return match ? `${match[1]}.${match[2]}.${match[3]}` : '날짜 없음'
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
