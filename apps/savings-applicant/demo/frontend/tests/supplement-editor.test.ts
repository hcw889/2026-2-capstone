import assert from 'node:assert/strict'
import test from 'node:test'
import { changedFields, editableValues, GROUPS } from '../src/pages/applicant/supplement-editor-model.ts'

test('Only submit actual edits and never include identity, signatures or calculated periods', () => {
  const original = editableValues({
    name: 'FAKE', mobile: 'FAKE', birth: '2000-01-01', signature: 'FAKE', workPeriod: 'FAKE',
    householdSize: '2인', transferIn: { y: '2021', m: '3', d: '1' }, employedAt: '2022-08-02',
    referralPaths: ['SNS'],
  })
  for (const key of ['name', 'mobile', 'birth', 'signature', 'workPeriod']) assert.ok(!(key in original))
  assert.equal(original.transferIn, '2021-03-01')
  assert.equal(original.employedAt, '2022-08-02')
  assert.deepEqual(changedFields(original, { ...original, name: 'FAKE', referralPaths: ['SNS'] }), {})
  assert.deepEqual(changedFields(original, { ...original, householdSize: '1인' }), { householdSize: '1인' })
  const paths = GROUPS.flatMap(([, fields]) => fields).find(([key]) => key === 'referralPaths')?.[2]
  assert.ok(Array.isArray(paths) && paths.includes('SNS'))
})

test('A hidden household count is not submitted when the applicant changes to a smaller household', () => {
  const original = editableValues({ householdSize: '10인 이상', householdSizeCount: '12' })
  assert.deepEqual(changedFields(original, { ...original, householdSize: '5인', householdSizeCount: '13' }),
    { householdSize: '5인' })
})
