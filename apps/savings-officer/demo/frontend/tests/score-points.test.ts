import assert from 'node:assert/strict'
import test from 'node:test'
import { SHEET_ROWS, samePoints, totalPoints } from '../src/pages/officer/score-points.ts'

test('Form 6 preview keeps unscored entries and counts each official band once', () => {
  const auto = { income: 0, residence: 25, work: 16, age: 7 }
  const edited = { ...auto, income: 40 }
  assert.equal(totalPoints(auto), 48)
  assert.equal(totalPoints(edited), 88)
  assert.equal(samePoints(auto, edited), false)
  assert.equal(samePoints(auto, { ...auto }), true)
  assert.equal(SHEET_ROWS.reduce((sum, row) => sum + Math.max(...row.bands.map(b => b[1])), 0), 100)
})

test('same total in different bands is a real correction', () => {
  const before = { income: 31, residence: 25, work: 22, age: 9 }
  const after = { ...before, income: 34, work: 19 }
  assert.equal(totalPoints(before), totalPoints(after))
  assert.equal(samePoints(before, after), false)
})
