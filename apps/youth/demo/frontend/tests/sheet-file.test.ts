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
