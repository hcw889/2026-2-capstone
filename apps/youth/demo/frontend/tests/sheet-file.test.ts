import assert from 'node:assert/strict'
import test from 'node:test'
import { canSaveSheet, sheetFileName, sheetRequest } from '../src/pages/officer/sheet-file.ts'

test('신청 목록 엑셀은 도와 시군 역할에만 표시한다', () => {
  assert.deepEqual(['province', 'city', 'town', ''].map(canSaveSheet), [true, true, false, false])
})

test('검색·정렬·페이지 범위를 유지하고 행은 식별자와 버전만 전송한다', () => {
  const list = {
    role: { key: 'province' }, scope: { region: '', town: '' },
    filters: { applied: { program: 'posting_7', sort: 'latest', queue: 'needs_check', q: 'A' } },
    page: 2, page_size: 2, total: 5,
    rows: [{ application_id: 3, revision: 4, name: '가상' }, { application_id: 2, revision: null }],
  }
  const request = sheetRequest(list)
  assert.equal(request.program, 'posting_7')
  assert.equal(request.queue, 'needs_check')
  assert.equal(request.sort, 'latest')
  assert.equal(request.q, 'A')
  assert.equal(request.page, 2)
  assert.equal(request.page_size, 2)
  assert.equal(request.total, list.total)
  assert.equal(request.visible.length, 2)
  assert.deepEqual(request.visible, list.rows.map(r => ({ application_id: r.application_id, revision: r.revision ?? null })))
})

test('엑셀 파일 이름은 안전한 서버 제안만 사용한다', () => {
  const name = '범용AI_공고7_신청목록_20261218.xlsx'
  assert.equal(sheetFileName("attachment; filename*=UTF-8''" + encodeURIComponent(name)), name)
  for (const value of ['../hidden.xlsx', 'sheet.html', '%FF', '']) {
    assert.equal(sheetFileName("filename*=UTF-8''" + value), '신청목록.xlsx')
  }
})

test('전체 상태는 현재 탭과 조회 조건을 유지하고 서버의 목록 버전을 보낸다', () => {
  const list = {
    role: { key: 'city' }, scope: { region: '전주시', town: '' },
    filters: { applied: { program: 'job_package', queue: 'selected', q: '가상', submitted_from: '2026-11-01',
      submitted_to: '2026-11-05', sort: 'submitted' } },
    job_sheet_version: 'a'.repeat(64), page: 1, page_size: 20, total: 0, rows: [],
  }
  const current = sheetRequest(list)
  assert.equal('all_statuses' in current, false)
  assert.deepEqual(sheetRequest(list, true), { ...current, all_statuses: true, job_sheet_version: list.job_sheet_version })
  assert.equal(current.region, '전주시')
  assert.equal(current.queue, 'selected')
  assert.equal(current.submitted_from, '2026-11-01')
  assert.equal(current.submitted_to, '2026-11-05')
  assert.equal('supplement_status' in current, false)
  const filtered = { ...list, filters: { applied: { ...list.filters.applied, queue: 'supplement', supplement_status: 'submitted' } } }
  for (const all of [false, true]) {
    const request = sheetRequest(filtered, all)
    assert.equal(request.supplement_status, 'submitted')
    assert.equal(request.queue, 'supplement')
    assert.equal(request.q, '가상')
  }
})
