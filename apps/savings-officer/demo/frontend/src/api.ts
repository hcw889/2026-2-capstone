import { requireReviewRevision, requireReviewRevisions } from './lib/review-revision.ts'
import { HttpError } from './lib/http-error.ts'
import { officerSessionResponse } from './officer-session.ts'
import { mockBulkDecision, mockDecision, mockOfficerList, mockOfficerSummary, mockReviewDetail, mockRoles } from './pages/officer/mock-data.ts'
import { sheetFileName } from './pages/officer/sheet-file.ts'
import type { ArrearsResult, ArrearsRules } from './pages/officer/arrears-model.ts'

export type DocStatus = 'PASS' | 'FAIL' | 'NEEDS_REVIEW'
export type DecisionKey = 'approve' | 'reject' | 'hold'
export type RoleKey = 'town' | 'city' | 'province'
export const ROLE_KEYS: RoleKey[] = ['town', 'city', 'province']
export interface Finding {
  /** 화면 로직용. 담당자에게는 보이지 않는다. */
  code: string
  /** 담당자용 짧은 제목 (백엔드 code_label). 코드 대신 이 값을 보인다. */
  title?: string
  message: string
  how_to_fix: string
  link: string
  severity: 'FAIL' | 'NEEDS_REVIEW'
  /** 응답 때 붙는 분류·설명 (backend review_reasons). 저장값이 아니다. */
  category?: string
  category_label?: string
  explanation?: string
  details?: string[]
}
/** 신청 단위 사유 (backend review_reasons.project_reasons). origin은 엔진이 저장한 원문이다. */
export interface ApplicationReason {
  code: string
  title?: string
  message: string
  doc_type: string | null
  severity?: 'FAIL' | 'NEEDS_REVIEW'
  category?: string
  category_label?: string
  explanation?: string
  details?: string[]
  document_id?: number | null
  slot_key?: string | null
  priority?: number
  stored_message?: string
  origin?: { code: string; message: string }
}
export interface BBox { page: number; x0: number; y0: number; x1: number; y1: number }
export interface OfficerRole {
  key: string
  name: string
  stage?: string
  scope?: string
  requires_region?: boolean
  requires_town?: boolean
  can_bulk?: boolean
  notes?: string[]
  actions: { key: DecisionKey; label: string; result_label: string; tone: string }[]
}
export interface OfficerRowDoc {
  column: string
  slot_key: string
  label: string
  short_label: string
  status: DocStatus | null
  status_label: string
  document_id: number | null
  required: boolean
}
export interface OfficerRow {
  ranking_pending?: boolean
  revision?: number | null
  application_id: number
  application_no: string
  name: string
  program_code: string
  region?: string
  town?: string
  ai_status?: DocStatus | null
  ai_status_label?: string
  total_score?: number | null
  score_adjusted?: boolean
  max_total?: number | null
  missing_count?: number
  submitted_at?: string | null
  decision?: DecisionKey | null
  decision_label?: string
  rank?: number | null
  documents?: OfficerRowDoc[]
  /** 보완 요청 상태(B1). 옛 응답에는 없을 수 있다. */
  supplement_state?: SupplementState | null
  supplement_deadline?: string | null
}
export interface OfficerScope {
  region: string
  town: string
  region_locked: boolean
  town_locked: boolean
  regions: string[]
  towns: string[]
}
export interface OfficerList {
  role?: OfficerRole
  scope?: OfficerScope
  rows: OfficerRow[]
  page: number
  page_count: number
  total: number
}
/** 목록을 부를 때의 역할과 관할. 역할이 시군·읍면동을 요구할 때만 region·town을 쓴다. */
export interface OfficerListQuery { role: RoleKey; region?: string; town?: string }
export interface ScoreItemRow {
  unverified_ocr_source?: boolean
  key: string
  label: string
  score: number
  max_score: number
  band: string
  basis: string
  source_doc: string | null
  source_document_id: number | null
  source_origin: string
  bbox: BBox | null
  incomplete: boolean
  source_slot_key: string | null
  source_file_url: string | null
  source_file_format: string | null
}

export type ScorePoints = Record<string, number>
export interface ScoreAdjustment {
  points: ScorePoints | null
  history: { role: string; at: string; reason: string; before: ScorePoints; after: ScorePoints }[]
}

export interface ScoreSheetData {
  ranking_pending?: boolean
  income_unverified?: boolean
  items: ScoreItemRow[]
  total: number
  max_total: number
  income_percent: number | null
  income_over_limit: boolean | null
  incomplete: boolean
  tiebreak: number[]
  notes: string[]
}

export interface OfficerDocument {
  document_id: number
  slot_key: string
  label: string
  expected_doc_type: string | null
  detected_doc_type: string | null
  status: DocStatus | null
  findings: Finding[]
  /** 담당자 화면용 분류·제목·설명 (backend review_reasons, 응답 시점). findings는 기존 응답 그대로다. */
  finding_views?: Finding[]
  /** 인라인 스트리밍 주소. 뷰어가 이 URL을 그대로 읽는다. */
  file_url: string
  file_name: string
  file_format: string
  page_index: number | null
  extracted: Record<string, string>
  bboxes: Record<string, BBox>
  ocr_confidence: number | null
  ocr_tier: string | null
  /** 실제로 글자를 읽은 엔진 (jbai·applevision·pdftext 등). 담당자 화면 전용 */
  ocr_engine: string | null
  /** 앞 엔진이 실패해 다른 엔진으로 대체한 사유 (예: 전북AI 응답 시간 초과) */
  ocr_fallback_reason: string | null
  /** 판독을 유지한 경우 담당자가 참고할 품질 메모 */
  ocr_quality_note: string | null
  payment_retry_note?: string | null
  declared_issue_date: string | null
  uploaded_at: string
  /** 담당자가 고친 판독값(12-17), 칸 이름별. 원래 판독값은 extracted에 그대로 있다. 옛 응답에는 없다. */
  corrections?: Record<string, OfficerFieldCorrection>
}
/** 담당자가 고친 판독값 한 칸. 판정·점수는 다시 계산하지 않는다. */
export interface OfficerFieldCorrection {
  value: string
  /** 고치기 전 화면에 보이던 판독값. 못 읽은 칸이었으면 null */
  original: string | null
  role: string | null
  role_name?: string | null
  at: string | null
}


export interface OfficerForm {
  form_no: string
  public_form: string
  label: string
  file_url: string
  file_name: string
}

/** 보완 요청 상태(B1). 저장하지 않고 서버가 요청·제출 시각과 기한으로 계산한다(rules/supplement.py). */
export type SupplementState = 'none' | 'open' | 'expired' | 'submitted'

/** 보완 요청 대상으로 고를 수 있는 서류 칸. 올리지 않은 필수 서류는 document_id가 null이다. */
export interface SupplementSlot {
  slot_key: string
  label: string
  document_id: number | null
  required: boolean
}

/** 상세의 보완 정책. allowed가 거짓이면 기존 '보완 요청이 없는 사업' 경고를 그대로 보인다. */
export interface SupplementPolicy {
  allowed: boolean
  days: number | null
  trigger: 'submission' | 'officer'
  /** 도청 결정 전 가정값 표시(예: '데모 추정치'). */
  days_note: string | null
  can_request: boolean
  request_roles: RoleKey[]
  slots: SupplementSlot[]
}

/** 상세의 보완 기한 블록. 두배적금(trigger=officer)은 state·targets 등이 함께 온다. */
export interface SupplementRecord {
  message?: string
  changes?: { label: string; before: string | null; after: string | null; before_urls?: string[]; after_url?: string }[]
  previous?: { status: string; score: number | null }
  rejudged?: { status: string; score: number | null }
  requested_at?: string | null
  submitted_at?: string | null
}

export interface OfficerSupplement extends SupplementRecord {
  history?: SupplementRecord[]
  days: number | null
  deadline: string | null
  days_left: number
  hours_left: number
  expired: boolean
  notice: string
  state?: Exclude<SupplementState, 'none'>
  targets?: { slot_key: string; label: string; reason: string; document_id: number | null; file_url?: string }[]
  requested_at?: string | null
  requested_role?: string | null
  submitted_at?: string | null
  days_note?: string | null
}

/** 신청서(서식1) 입력값 한 줄. 값이 없으면 null이고 화면은 '입력 없음'으로 그린다. 담당자 응답 전용. */
export interface ApplicationFormRow {
  key: string
  label: string
  value: string | null
}

/** 신청인·비상연락·가구·근로·계좌·기타 묶음 (backend officer_form_view). */
export interface ApplicationFormGroup {
  key: string
  label: string
  rows: ApplicationFormRow[]
}

export interface ReviewDetailData {
  revision: number | null
  application_id: number
  application_no: string
  name: string
  program_code: string
  region: string
  town: string
  ai: {
    evidence_review_required?: boolean
    final_status: DocStatus | null
    recommended_action: string
    reasons: ApplicationReason[]
    /** 감사·진단: 엔진이 저장한 신청 단위 사유 원문 (구 응답에는 없다). */
    stored_reasons?: ApplicationReason[]
  }
  score_sheet: ScoreSheetData
  score_adjustment?: ScoreAdjustment | null
  documents: OfficerDocument[]
  forms: OfficerForm[]
  /** 신청서 입력 내용(B2). 이 칸이 없는 옛 응답에서는 빠질 수 있다. */
  application_form?: ApplicationFormGroup[]
  /** 보완 기한·요청(B1). 옛 응답에는 supplement_policy가 없을 수 있다. */
  supplement?: OfficerSupplement | null
  supplement_policy?: SupplementPolicy
  decision: { decision: DecisionKey | null; label: string; memo: string | null }
  role: OfficerRole
}

/** 최종 판정 패널 맨 위의 AI 종합의견. 저장된 판정을 풀어 쓴 참고 문구이며 판정을 바꾸지 않는다. */
/** 근거 한 건. 화면에는 코드 대신 label(담당자 문구)과 kind_label(규칙 판정·자동 대조 등)을 보인다. */
export interface SummaryEvidence {
  code: string
  label: string
  kind: 'rule' | 'auto' | 'eligibility' | 'score' | string
  kind_label: string
}
export interface SummaryCheckPoint {
  slot_key: string | null
  title: string
  detail: string
  /** 근거 코드. 서버가 입력에 있던 코드만 남긴다. 화면에는 evidence를 쓴다. */
  codes: string[]
  evidence: SummaryEvidence[]
  /** 원본에서 강조할 판독 항목(문서 bboxes의 키). 위치가 없으면 null. */
  field: string | null
}
export interface OfficerSummary {
  headline: string
  status_explanation: string
  check_points: SummaryCheckPoint[]
  document_notes: { slot_key: string; note: string }[]
  score_note: string
  /** jbai = 전북AI 생성, rules = 제공자 꺼짐·실패 시 규칙 기반 대체 요약 */
  source: 'jbai' | 'rules' | string
  label: string
  model: string | null
  generated_at: string
  cached: boolean
}

async function json<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...init?.headers },
  })
  officerSessionResponse(path, response)
  if (!response.ok) throw await HttpError.fromResponse(response, `요청을 처리하지 못했습니다 (${response.status})`)
  return response.json() as Promise<T>
}

/**
 * 담당자 신청 목록 표(xlsx, 묶음 B3). 원본 서류와 파일 주소는 들어 있지 않다.
 * 범위는 목록과 같은 역할·시군·읍면동이다. 세션이 끝났으면 다른 담당자 API처럼 로그인 화면으로 돌아간다.
 */
export async function fetchOfficerSheet(query: OfficerListQuery, shown: OfficerRow[]): Promise<{ blob: Blob; name: string }> {
  const params = new URLSearchParams({ role: query.role })
  if (query.region) params.set('region', query.region)
  if (query.town) params.set('town', query.town)
  const path = `/api/officer/application-sheet.xlsx?${params}`
  const response = await fetch(path, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(shown.map(({ application_id, revision }) => ({ application_id, revision: revision ?? null }))),
    cache: 'no-store', signal: AbortSignal.timeout(60000),
  })
  officerSessionResponse(path, response)
  if (!response.ok) throw await HttpError.fromResponse(response, `신청 목록 표를 만들지 못했습니다 (${response.status})`)
  return { blob: await response.blob(), name: sheetFileName(response.headers.get('content-disposition')) }
}

/**
 * 적립금 납입 확인(묶음 B4). 입금 파일(거래 내역 또는 적립금 내역 확인서, xlsx·CSV)과 참여자 명부를 보내 대조 결과와
 * 결과 표(xlsx, base64)를 받는다. 명부는 확인서일 때 빼도 된다(12-17 사용자 결정, 거래 내역이면 서버가 400으로 안내).
 *
 * 올린 파일과 결과는 서버에 남지 않는다. 400·403·503은 서버가 만든 안내 문장(어느 파일의 무엇이 문제인지)을 그대로 보인다.
 */
export async function postArrearsCheck(input: {
  role: RoleKey; region?: string; month: string; dueDay: number; roster: File | null; deposits: File
}): Promise<ArrearsResult> {
  const params = new URLSearchParams({ role: input.role })
  if (input.role === 'city' && input.region) params.set('region', input.region)
  const path = `/api/officer/arrears/check?${params}`
  const form = new FormData()
  form.set('month', input.month)
  form.set('due_day', String(input.dueDay))
  if (input.roster) form.set('roster', input.roster)
  form.set('deposits', input.deposits)
  const response = await fetch(path, { method: 'POST', body: form, cache: 'no-store', signal: AbortSignal.timeout(90000) })
  officerSessionResponse(path, response)
  if (!response.ok) {
    if ([400, 403, 503].includes(response.status)) {
      const body = await response.clone().json().catch(() => null) as { detail?: unknown } | null
      if (typeof body?.detail === 'string' && body.detail) throw new HttpError(response.status, body.detail)
    }
    throw await HttpError.fromResponse(response, `대조하지 못했습니다 (${response.status})`)
  }
  return response.json() as Promise<ArrearsResult>
}
export const fetchArrearsRules = (role: RoleKey): Promise<ArrearsRules> =>
  json(`/api/officer/arrears/rules?role=${role}`, { cache: 'no-store', signal: AbortSignal.timeout(10000) })

// 목업은 명시한 미리보기에서만 사용한다. 빈 DB와 서버 오류는 그대로 표시한다.
export const isOfficerMockActive = () => new URLSearchParams(window.location.search).get('mock') === '1'
export const fetchOfficerRoles = (): Promise<OfficerRole[]> => isOfficerMockActive()
  ? Promise.resolve(mockRoles())
  : json('/api/officer/roles')
export const fetchOfficerList = (query: OfficerListQuery, page: number): Promise<OfficerList> => {
  if (isOfficerMockActive()) return Promise.resolve(mockOfficerList(query, page))
  const params = new URLSearchParams({ role: query.role, program: 'double_savings', page_size: '200', page: String(page) })
  if (query.region) params.set('region', query.region)
  if (query.town) params.set('town', query.town)
  return json(`/api/officer/applications?${params}`)
}
export const fetchReviewDetail = async (id: number, role: RoleKey = 'province'): Promise<ReviewDetailData> => isOfficerMockActive()
  ? Promise.resolve(mockReviewDetail(id, role))
  : json(`/api/officer/applications/${id}?role=${role}`, { signal: AbortSignal.timeout(15000), cache: 'no-store' })
export const fetchOfficerSummary = (id: number, role: RoleKey = 'province'): Promise<OfficerSummary> => isOfficerMockActive()
  ? Promise.resolve(mockOfficerSummary(id))
  : json(`/api/officer/applications/${id}/summary?role=${role}`)
export const regenerateOfficerSummary = (id: number, role: RoleKey = 'province'): Promise<OfficerSummary> => isOfficerMockActive()
  ? Promise.resolve(mockOfficerSummary(id))
  : json(`/api/officer/applications/${id}/summary?role=${role}`, { method: 'POST' })
export const postDecision = (id: number, decision: DecisionKey, memo: string, role: RoleKey, expectedRevision: number): Promise<unknown> => {
  if (isOfficerMockActive()) return Promise.resolve(mockDecision(id, decision, memo, role))
  requireReviewRevision(expectedRevision)
  return json(`/api/officer/applications/${id}/decision`, {
    method: 'POST', body: JSON.stringify({ role, decision, memo, expected_revision: expectedRevision }), signal: AbortSignal.timeout(15000),
  })
}
/** 보완 요청(B1). 화면이 이미 보여 준 revision만 보낸다. 미리보기(mock=1)에서는 보내지 않는다. */
export const postSupplementRequest = (id: number, message: string, role: RoleKey, expectedRevision: number): Promise<unknown> => {
  if (isOfficerMockActive()) return Promise.reject(new Error('미리보기에서는 보완 요청을 보내지 않습니다.'))
  requireReviewRevision(expectedRevision)
  return json(`/api/officer/applications/${id}/supplement-request`, {
    method: 'POST', body: JSON.stringify({ role, message, expected_revision: expectedRevision }), signal: AbortSignal.timeout(15000),
  })
}
/**
 * 판독값 수정(12-17). value가 null이면 원래 판독값으로 되돌린다. 화면이 이미 보여 준 revision만 보낸다.
 * 미리보기(mock=1)에서는 보내지 않는다.
 */
export const postFieldCorrection = (
  id: number, documentId: number, field: string, value: string | null, role: RoleKey, expectedRevision: number,
): Promise<{ revision: number; correction: OfficerFieldCorrection | null }> => {
  if (isOfficerMockActive()) return Promise.reject(new Error('미리보기에서는 판독값을 고치지 않습니다.'))
  requireReviewRevision(expectedRevision)
  return json(`/api/officer/applications/${id}/field-correction`, {
    method: 'POST', body: JSON.stringify({ role, document_id: documentId, field, value, expected_revision: expectedRevision }),
    signal: AbortSignal.timeout(15000),
  })
}
export function postScoreCorrection(id: number, role: RoleKey, expectedRevision: number, points: ScorePoints | null, reason: string) {
  if (isOfficerMockActive()) return Promise.reject(new Error('미리보기에서는 점수를 저장할 수 없습니다.'))
  requireReviewRevision(expectedRevision)
  return json<{ revision: number }>(`/api/officer/applications/${id}/score-correction`, {
    method: 'POST', body: JSON.stringify({ role, expected_revision: expectedRevision, points, reason }),
    signal: AbortSignal.timeout(15000),
  })
}

export const postBulkDecision = (ids: number[], decision: DecisionKey, memo: string, role: RoleKey, expectedRevisions: Record<number, number | null | undefined>): Promise<{ processed: number }> => {
  if (isOfficerMockActive()) return Promise.resolve(mockBulkDecision(ids, decision, memo, role))
  requireReviewRevisions(ids, expectedRevisions)
  return json('/api/officer/applications/decisions', {
    method: 'POST', body: JSON.stringify({ role, decision, memo, application_ids: ids, expected_revisions: expectedRevisions }),
  })
}

export interface IntakeSettings {
  version: number
  enabled: boolean
  starts_at: string
  ends_at: string
}
export interface OfficerIntake extends IntakeSettings {
  phase: 'upcoming' | 'open' | 'closed'
  refresh_ms: number
  can_edit: boolean
  history: (IntakeSettings & { changed_at: string; changed_by: string })[]
}
const intakePath = '/api/officer/programs/double_savings/intake'
const criteriaPath = '/api/officer/programs/double_savings/criteria?role=province'
export interface OfficerCriteria {
  version: number
  supplement: { allowed: boolean; days: number | null }
}
export const fetchOfficerCriteria = () =>
  json<{ current: OfficerCriteria }>(criteriaPath, { cache: 'no-store', signal: AbortSignal.timeout(10000) })
export const saveSupplementPolicy = (current: OfficerCriteria, days: number | null) =>
  json<OfficerCriteria>(criteriaPath, {
    method: 'PUT', signal: AbortSignal.timeout(15000),
    body: JSON.stringify({ ...current, supplement: { allowed: days !== null, days } }),
  })
export const fetchOfficerIntake = () => json<OfficerIntake>(intakePath, { cache: 'no-store', signal: AbortSignal.timeout(10000) })
export const saveOfficerIntake = (settings: IntakeSettings) =>
  json<OfficerIntake>(intakePath, { method: 'PUT', body: JSON.stringify(settings), signal: AbortSignal.timeout(15000) })
