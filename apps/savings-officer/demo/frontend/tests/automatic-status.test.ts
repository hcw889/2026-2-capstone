import assert from 'node:assert/strict'
import test from 'node:test'
import { automaticStatus } from '../src/pages/officer/automatic-status.ts'

test('자동 미충족은 확인 필요로 표시하고 미심사와 적합은 구분한다', () => {
  assert.deepEqual(automaticStatus('FAIL'), { label: '확인 필요', tone: 'needs_review', icon: '?' })
  assert.deepEqual(automaticStatus('NEEDS_REVIEW'), automaticStatus('FAIL'))
  assert.equal(automaticStatus('PASS').label, '적합')
  assert.equal(automaticStatus(null).label, '미심사')
  assert.equal(automaticStatus(undefined).label, '미심사')
})
