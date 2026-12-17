import assert from 'node:assert/strict'
import test from 'node:test'
import type { DecisionKey, DocStatus, OfficerFieldCorrection, OfficerRow } from '../src/api.ts'
import { HttpError } from '../src/lib/http-error.ts'
import { SORT_COLUMNS, SORT_PRESETS, nextSort, presetOf, sortRows, statusRank, type SortState } from '../src/pages/officer/list-model.ts'
import { editableField } from '../src/pages/officer/field-format.ts'
import {
  correctionError, correctionInputError, correctionMeta, correctionStartValue, normalizeCorrection,
} from '../src/pages/officer/field-correction.ts'

function row(id: number, patch: Partial<OfficerRow> = {}): OfficerRow {
  return {
    application_id: id, application_no: `FAKE-2026-${String(id).padStart(6, '0')}`, name: `가상${id}`,
    program_code: 'double_savings', region: '전주시', town: '가상동', ai_status: 'NEEDS_REVIEW' as DocStatus,
    total_score: null, max_total: 100, submitted_at: `2026-03-0${id}T09:00:00`, decision: null, documents: [],
    ...patch,
  }
}
const ids = (rows: OfficerRow[], sort: SortState) => sortRows(rows, sort).map((item) => item.application_id)

test('score sorts high first on the first click and keeps unscored rows at the bottom both ways', () => {
  const rows = [row(1, { total_score: 70 }), row(2, { total_score: null }), row(3, { total_score: 91 }), row(4, { total_score: 70 })]
  const first = nextSort(SORT_PRESETS.importance, 'score')
  assert.deepEqual(first, { field: 'score', direction: 'desc' })
  assert.deepEqual(ids(rows, first), [3, 1, 4, 2])
  assert.deepEqual(ids(rows, nextSort(first, 'score')), [1, 4, 3, 2])
})

test('names and regions follow Korean order; application numbers and times follow their text order', () => {
  const rows = [
    row(1, { name: '하가상', region: '익산시' }), row(2, { name: '가가상', region: '군산시' }),
    row(3, { name: '나가상', region: undefined }), row(4, { name: '다가상', region: '전주시', town: '가동' }),
  ]
  assert.deepEqual(ids(rows, { field: 'name', direction: 'asc' }), [2, 3, 4, 1])
  assert.deepEqual(ids(rows, { field: 'name', direction: 'desc' }), [1, 4, 3, 2])
  assert.deepEqual(ids(rows, { field: 'region', direction: 'asc' }), [2, 1, 4, 3])
  assert.deepEqual(ids(rows, { field: 'application_no', direction: 'desc' }), [4, 3, 2, 1])
  assert.deepEqual(ids(rows, { field: 'submitted_at', direction: 'asc' }), [1, 2, 3, 4])
})

test('status order puts review work first and decisions after, ties by submitted time', () => {
  const decided = (id: number, decision: DecisionKey) => row(id, { decision })
  const rows = [decided(1, 'reject'), row(2, { ai_status: 'PASS' }), row(3, { ai_status: 'FAIL' }), decided(4, 'approve'),
    row(5, { ai_status: null }), row(6, { ai_status: 'NEEDS_REVIEW' }), decided(7, 'hold')]
  assert.deepEqual(ids(rows, { field: 'status', direction: 'asc' }), [6, 3, 5, 2, 7, 4, 1])
  assert.equal(statusRank({ decision: null, ai_status: 'NEEDS_REVIEW' }) < statusRank({ decision: 'hold', ai_status: 'PASS' }), true)
})

test('clicking the same column flips the direction; presets light only when the state matches', () => {
  const byName = nextSort(SORT_PRESETS.latest, 'name')
  assert.deepEqual(byName, { field: 'name', direction: 'asc' })
  assert.deepEqual(nextSort(byName, 'name'), { field: 'name', direction: 'desc' })
  assert.equal(presetOf(byName), null)
  assert.equal(presetOf({ field: 'submitted_at', direction: 'desc' }), 'latest')
  assert.equal(presetOf({ field: 'submitted_at', direction: 'asc' }), 'oldest')
  assert.equal(presetOf(SORT_PRESETS.importance), 'importance')
  assert.deepEqual(SORT_COLUMNS.map((column) => column.label), ['신청번호', '성명', '시군·읍면동', '접수일시', '점수', '처리상태'])
})

test('sorting never mutates the list it was given', () => {
  const rows = [row(3, { total_score: 1 }), row(1, { total_score: 3 }), row(2, { total_score: 2 })]
  const before = structuredClone(rows)
  sortRows(rows, { field: 'score', direction: 'desc' })
  sortRows(rows, 'oldest')
  assert.deepEqual(rows, before)
})

test('only one-line readings are editable: unread and plain values yes, flags, codes and JSON no', () => {
  assert.equal(editableField('성명', '가상인물'), true)
  assert.equal(editableField('발급일', ''), true)
  assert.equal(editableField('발급일', null), true)
  assert.equal(editableField('금액', 12000), true)
  assert.equal(editableField('본인여부', 'true'), false)
  assert.equal(editableField('가입이력', '[{"구분":"직장"}]'), false)
  assert.equal(editableField('주소이력', '{"a":1}'), false)
  assert.equal(editableField('메모', '[참고] 괄호로 시작하는 글'), true)
  assert.equal(editableField('원본이미지크기', '100x200'), false)
})

test('correction input is trimmed like the server and must change the shown value', () => {
  assert.equal(normalizeCorrection('  가상  인물\n'), '가상 인물')
  assert.equal(correctionInputError('   ', '가상인물'), '고친 값을 입력해 주세요.')
  assert.equal(correctionInputError(' 가상인물 ', '가상인물'), '바뀐 내용이 없습니다.')
  assert.equal(correctionInputError('가'.repeat(201), '가상인물'), '200자까지 입력할 수 있습니다.')
  assert.equal(correctionInputError('가상 인물', '가상인물'), null)
})

test('editor starts from the corrected value, else the plain reading, and shows who and when', () => {
  const correction: OfficerFieldCorrection = { value: '가상 인물', original: '가상인물', role: 'city', role_name: '시군', at: '2026-12-17T19:30:05' }
  assert.equal(correctionStartValue('가상인물', correction), '가상 인물')
  assert.equal(correctionStartValue('가상인물', undefined), '가상인물')
  assert.equal(correctionStartValue(null, undefined), '')
  assert.equal(correctionStartValue(12000, undefined), '12000')
  assert.equal(correctionMeta(correction), '시군 담당자 · 2026.12.17 19:30')
  assert.equal(correctionMeta({ ...correction, role_name: null, at: null }), 'city')
  assert.equal(correctionMeta({ ...correction, role_name: '도 담당자' }), '도 담당자 · 2026.12.17 19:30')
})

test('save failures are explained by status without claiming success', () => {
  assert.match(correctionError(new HttpError(409, 'x', 'REVIEW_REVISION_CONFLICT')), /충돌/)
  assert.match(correctionError(new HttpError(428, 'x')), /428/)
  assert.match(correctionError(new HttpError(401, 'x')), /로그인/)
  assert.match(correctionError(new HttpError(400, 'x')), /400/)
  assert.match(correctionError(new Error('미리보기에서는 판독값을 고치지 않습니다.')), /미리보기/)
})
