import {
  ADMIN_WORK_FORMS, HOUSEHOLD_SIZES, HOUSEHOLD_TYPES, SAVING_PURPOSES, WORK_TYPES, WORKPLACE_REGIONS,
  type Form1Value,
} from '../../forms/form1-model.ts'
import { FORM_FIELD_KEYS } from '../../forms/form-field-bindings.ts'
import { ymdToISO, type YMD } from '../../forms/ymd.ts'

export type Edits = Record<string, string | string[]>
type Editable = Exclude<keyof Form1Value, 'name' | 'birth' | 'mobile' | 'bankbookFileName'>
type Field = [Editable, string, (readonly string[] | 'date' | 'email')?]

export const GROUPS: [string, Field[]][] = [
  ['가구와 거주', [
    ['householdSize', '가구원 수', HOUSEHOLD_SIZES], ['householdSizeCount', '가구원 수 (10인 이상)'],
    ['transferIn', '전북 연속 거주 시작일', 'date'], ['householdType', '가구 유형', HOUSEHOLD_TYPES],
  ]],
  ['근로', [
    ['employedAt', '현 직장 입사일', 'date'], ['workType', '근로 형태', WORK_TYPES],
    ['workplaceRegion', '사업장 소재지', WORKPLACE_REGIONS], ['workplaceName', '사업장명'],
    ['adminWorkForm', '행정기관 근무 형태', ADMIN_WORK_FORMS], ['workplaceAddress', '사업장 주소'],
    ['workplaceContact', '사업장 연락처'],
  ]],
  ['신청인과 비상연락처', [
    ['gender', '성별', ['남', '여']], ['address', '주소'], ['email', '이메일', 'email'],
    ['ecName', '비상연락 성명'], ['ecRelation', '관계'], ['ecContact', '비상연락처'],
  ]],
  ['계좌', [['bankName', '은행'], ['accountNo', '계좌번호'], ['accountHolder', '예금주']]],
  ['적금과 사업 참여', [
    ['savingPurpose', '적금 목적', SAVING_PURPOSES], ['priorJoined', '유사 사업 참여', ['미참여', '참여']],
    ['priorName', '참여 사업명'], ['priorPeriod', '참여 기간'], ['priorAmount', '지원 금액'],
    ['referralPaths', '알게 된 경로', FORM_FIELD_KEYS['서식1'].filter(k => k.startsWith('referralPaths.')).map(k => k.slice(14))],
  ]],
]

export function editableValues(form: Record<string, unknown>): Edits {
  const fields: Edits = {}
  for (const [, group] of GROUPS) {
    for (const [key, , type] of group) {
      const value = form[key]
      if (type === 'date' && value && typeof value === 'object') {
        fields[key] = ymdToISO(value as YMD)
      } else if (key === 'referralPaths') {
        fields[key] = Array.isArray(value) ? value.map(String) : []
      } else fields[key] = String(value ?? '')
    }
  }
  return fields
}

export function changedFields(original: Edits, current: Edits): Edits {
  const changes: Edits = {}
  for (const key of Object.keys(original)) {
    if (key === 'householdSizeCount' && current.householdSize !== '10인 이상') continue
    const value = current[key]
    const next = typeof value === 'string' ? value.trim() : value
    if (JSON.stringify(original[key]) !== JSON.stringify(next)) changes[key] = next
  }
  return changes
}
