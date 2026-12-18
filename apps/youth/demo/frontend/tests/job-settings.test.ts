import assert from 'node:assert/strict'
import test from 'node:test'
import { changedSettings, periodError } from '../src/pages/officer/builtin-settings.ts'
import { guidancePreview } from '../src/pages/applicant/guidance-preview.ts'

const base = { apply_start: '2026-03-01', apply_end: '2026-03-31', guidance_text: '기본 안내문', title: '사업명' }

test('only modified dates and guidance can be sent, never the rule-bound title', () => {
  const edited = { ...base, title: '수정', apply_end: '2026-04-01' }
  assert.deepEqual(changedSettings(base, edited), { apply_end: edited.apply_end })
  assert.deepEqual(changedSettings(base, { ...base, guidance_text: '' }), { guidance_text: '' })
  assert.deepEqual(changedSettings(base, base), {})
})

test('incomplete and reversed dates are blocked, same-day applications are valid', () => {
  assert.ok(periodError({ ...base, apply_end: '' }))
  assert.ok(periodError({ ...base, apply_start: '2026-04-01' }))
  assert.equal(periodError({ ...base, apply_end: base.apply_start }), '')
})

test('the first nonempty line stays visible and long guidance can be expanded', () => {
  assert.deepEqual(guidancePreview('  안내문\n'), { summary: '안내문', expandable: false })
  assert.deepEqual(guidancePreview('\n 지원 대상\r\n서류\n금액'), { summary: '지원 대상', expandable: true })
  assert.deepEqual(guidancePreview('가'.repeat(170)), { summary: '가'.repeat(160) + '…', expandable: true })
})
