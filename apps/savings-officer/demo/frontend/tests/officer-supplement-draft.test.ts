import assert from 'node:assert/strict'
import test from 'node:test'
import { ReviewDraft, type ReviewSnapshot } from '../src/pages/officer/review-draft.ts'
import { reviewSaveError } from '../src/pages/officer/review-save.ts'

const row = (memo = 'server', decision: string | null = null, revision = 1): ReviewSnapshot => ({ revision, decision: { decision, memo } })

function setup() {
  let server = row()
  const editor = new ReviewDraft(async () => server, async () => {}, reviewSaveError)
  return { editor, set server(value: ReviewSnapshot) { server = value } }
}

test('own supplement request (+1 revision, same decision and memo) is adopted without a conflict and keeps the memo draft', async () => {
  const s = setup(); await s.editor.check(); s.editor.edit('typing a memo')
  s.server = row('server', null, 2)
  await s.editor.adoptOwnWrite(1, '보완 요청을 보냈습니다.')
  assert.equal(s.editor.state.conflict, false)
  assert.equal(s.editor.state.needsCheck, false)
  assert.equal(s.editor.state.data?.revision, 2)
  assert.equal(s.editor.state.memo, 'typing a memo')
  assert.equal(s.editor.state.phase, 'DIRTY')
  assert.equal(s.editor.state.message, '보완 요청을 보냈습니다.')
  // The adopted state is the new baseline: a plain check finds nothing changed.
  await s.editor.check(); assert.equal(s.editor.state.conflict, false)
})

for (const [label, changed] of [
  ['another writer also advanced the revision', row('server', null, 3)],
  ['another officer changed the memo', row('someone else', null, 2)],
  ['another officer decided', row('server', 'approve', 2)],
] as const) test(`${label}: conflict gate stays closed`, async () => {
  const s = setup(); await s.editor.check()
  s.server = changed
  await s.editor.adoptOwnWrite(1, 'unused')
  assert.equal(s.editor.state.conflict, true)
  assert.equal(s.editor.state.needsCheck, true)
  assert.equal(s.editor.state.phase, 'CONFLICT')
})
