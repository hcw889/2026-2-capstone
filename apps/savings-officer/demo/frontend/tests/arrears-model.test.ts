import assert from 'node:assert/strict'
import test from 'node:test'
import {
  ARREARS_PATH, arrearsFileName, arrearsReady, arrearsUrl, base64Bytes, canUseArrears, defaultMonth, DEFAULT_SHEET_NAME,
  filterParticipants, formatCount, formatDay, formatDifference, formatFullDay, formatWon, isArrearsPath, isConfirmation,
  looksInDevelopment, monthOk, STATUS_ORDER, summaryLine,
} from '../src/pages/officer/arrears-model.ts'

test('only city and province roles use the arrears check, like the server', () => {
  assert.equal(canUseArrears('city'), true)
  assert.equal(canUseArrears('province'), true)
  assert.equal(canUseArrears('town'), false)
})

test('the arrears view has its own address and keeps the mock flag', () => {
  assert.equal(isArrearsPath(ARREARS_PATH), true)
  assert.equal(isArrearsPath('/officer/arrears/'), true)
  assert.equal(isArrearsPath('/officer'), false)
  assert.equal(isArrearsPath('/officer/review/3'), false)
  assert.equal(arrearsUrl(false), '/officer/arrears')
  assert.equal(arrearsUrl(true), '/officer/arrears?mock=1')
})

test('default month and month validation', () => {
  assert.equal(defaultMonth(new Date(2026, 11, 17)), '2026-12')
  assert.equal(defaultMonth(new Date(2027, 0, 2)), '2027-01')
  assert.equal(monthOk('2026-12'), true)
  assert.equal(monthOk('2026-13'), false)
  assert.equal(monthOk('26-12'), false)
})

test('amounts, differences and days read like the server notes', () => {
  assert.equal(formatWon(100000), '100,000원')
  assert.equal(formatDifference(-50000), '-50,000원')
  assert.equal(formatDifference(50000), '+50,000원')
  assert.equal(formatDifference(0), '0원')
  assert.equal(formatDay('2026-12-03'), '12월 3일')
  assert.equal(formatDay(null), '날짜 없음')
})

test('status chips filter the table and the summary keeps the server order', () => {
  const rows = [{ status: 'paid' as const }, { status: 'unpaid' as const }, { status: 'paid' as const }]
  assert.equal(filterParticipants(rows, 'paid').length, 2)
  assert.equal(filterParticipants(rows, 'all').length, 3)
  assert.deepEqual(STATUS_ORDER, ['unpaid', 'amount_mismatch', 'needs_review', 'paid'])
  assert.equal(summaryLine({ unpaid: 3, amount_mismatch: 2, needs_review: 0, paid: 3, unmatched_deposits: 1, total: 8 }),
    '미납 3 · 금액 차이 2 · 확인 필요 0 · 납입 3')
})

test('photo and PDF picks get the in-development hint; the server still decides by content', () => {
  assert.equal(looksInDevelopment('입금내역.PDF'), true)
  assert.equal(looksInDevelopment('scan.jpeg'), true)
  assert.equal(looksInDevelopment('입금내역.xlsx'), false)
  assert.equal(looksInDevelopment('입금내역.csv'), false)
})

test('the saved file name is cleaned and must be xlsx', () => {
  assert.equal(arrearsFileName('적립금_납입확인_2026-12_전체_20261217.xlsx'), '적립금_납입확인_2026-12_전체_20261217.xlsx')
  assert.equal(arrearsFileName('../a/b.xlsx'), '.._a_b.xlsx')
  assert.equal(arrearsFileName('x.exe'), DEFAULT_SHEET_NAME)
  assert.equal(arrearsFileName(undefined), DEFAULT_SHEET_NAME)
})

test('base64 sheet bytes decode exactly', () => {
  assert.deepEqual([...base64Bytes(btoa('PK\x03\x04'))], [0x50, 0x4b, 0x03, 0x04])
})

test('a confirmation file alone is enough to check; the roster is optional (12-17 decision)', () => {
  const file = new File(['x'], '확인서.xlsx')
  assert.equal(arrearsReady({ month: '2026-12', deposits: file, role: 'province', region: '' }), true)
  assert.equal(arrearsReady({ month: '2026-12', deposits: null, role: 'province', region: '' }), false)
  assert.equal(arrearsReady({ month: '2026-13', deposits: file, role: 'province', region: '' }), false)
  assert.equal(arrearsReady({ month: '2026-12', deposits: file, role: 'city', region: '' }), false)
  assert.equal(arrearsReady({ month: '2026-12', deposits: file, role: 'city', region: '전주시' }), true)
  assert.equal(isConfirmation({ kind: 'confirmation' }), true)
  assert.equal(isConfirmation({ kind: 'transactions' }), false)
  assert.equal(isConfirmation({}), false)
})

test('confirmation values keep the year of the last payment and show counts in 회', () => {
  assert.equal(formatFullDay('2026-12-15'), '2026.12.15')
  assert.equal(formatFullDay(null), '날짜 없음')
  assert.equal(formatFullDay('12/15/26'), '날짜 없음')
  assert.equal(formatCount(8), '8회')
  assert.equal(formatCount(0), '0회')
  assert.equal(formatCount(null), '—')
  assert.equal(formatCount(undefined), '—')
})
