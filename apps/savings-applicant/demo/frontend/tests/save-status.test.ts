import assert from 'node:assert/strict'
import test from 'node:test'

import { clockText, saveStatusView } from '../src/lib/save-status.ts'

const at = new Date('2026-12-16T05:32:10Z') // 한국 시간 14:32

test('a finished save shows the Korean clock time of the last acknowledged write', () => {
  assert.equal(clockText(at), '14:32')
  assert.deepEqual(saveStatusView({ phase: 'saved', dirty: false, savedAt: at }), { tone: 'saved', text: '저장됨 14:32' })
})

test('saving and failure take precedence over unsaved changes and older successes', () => {
  assert.equal(saveStatusView({ phase: 'saving', dirty: true, savedAt: at }).tone, 'saving')
  assert.equal(saveStatusView({ phase: 'failed', dirty: true, savedAt: at }).tone, 'failed')
  assert.match(saveStatusView({ phase: 'failed', dirty: false, savedAt: at }).text, /입력은 이 화면에 남아 있습니다/)
})

test('an unsaved consent change is never reported as saved', () => {
  assert.deepEqual(saveStatusView({ phase: 'saved', dirty: true, savedAt: at }), { tone: 'dirty', text: '아직 저장하지 않은 변경이 있습니다.' })
})

test('before any write the line says saving is automatic', () => {
  assert.deepEqual(saveStatusView({ phase: 'idle', dirty: false, savedAt: null }), { tone: 'idle', text: '입력한 내용은 자동으로 저장됩니다.' })
})
