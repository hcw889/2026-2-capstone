import assert from 'node:assert/strict'
import test from 'node:test'
import { canSaveSheet, DEFAULT_SHEET_NAME, sheetFileName } from '../src/pages/officer/sheet-file.ts'

test('only the roles the server allows show the sheet button', () => {
  assert.equal(canSaveSheet('city'), true)
  assert.equal(canSaveSheet('province'), true)
  assert.equal(canSaveSheet('town'), false)
})

test('file name comes from the encoded header and falls back safely', () => {
  const encoded = encodeURIComponent('두배적금_신청목록_20261216.xlsx')
  assert.equal(sheetFileName(`x; filename="application-sheet.xlsx"; filename*=UTF-8''${encoded}`), '두배적금_신청목록_20261216.xlsx')
  assert.equal(sheetFileName(null), DEFAULT_SHEET_NAME)
  assert.equal(sheetFileName('x; filename="a.xlsx"'), DEFAULT_SHEET_NAME)
  assert.equal(sheetFileName("x; filename*=UTF-8''%E0%A4%A"), DEFAULT_SHEET_NAME)
  assert.equal(sheetFileName(`x; filename*=UTF-8''${encodeURIComponent('../evil.exe')}`), DEFAULT_SHEET_NAME)
  assert.equal(sheetFileName(`x; filename*=UTF-8''${encodeURIComponent('a/b:c.xlsx')}`), 'a_b_c.xlsx')
})
