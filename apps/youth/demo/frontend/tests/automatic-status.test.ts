import assert from 'node:assert/strict'
import test from 'node:test'
import { automaticStatus, unmetDocuments } from '../src/pages/officer/automatic-status.ts'

test('자동 미충족은 확인 필요로 표시하고 미심사와 적합은 구분한다', () => {
  assert.deepEqual(automaticStatus('FAIL'), { label: '확인 필요', tone: 'needs_review', icon: '?' })
  assert.deepEqual(automaticStatus('NEEDS_REVIEW'), automaticStatus('FAIL'))
  assert.equal(automaticStatus('PASS').label, '적합')
  assert.equal(automaticStatus(null).label, '미심사')
  assert.equal(automaticStatus(undefined).label, '미심사')
})

test('판독 보류는 미충족 근거에서 제외한다', () => {
  assert.deepEqual(unmetDocuments([
    { label: '서류 A', status: 'NEEDS_REVIEW', findings: [] },
    { label: '서류 B', status: 'FAIL', findings: [], finding_views: [
      { severity: 'NEEDS_REVIEW', code: 'LOW_CONFIDENCE', message: '판독 보류' },
      { severity: 'FAIL', code: 'BEFORE', message: '기준일 전 발급', title: '발급일 기준 미충족' },
    ] },
  ]), ['서류 B — 발급일 기준 미충족'])
})
