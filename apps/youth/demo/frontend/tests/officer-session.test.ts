import assert from 'node:assert/strict'
import test from 'node:test'
import { officerReturnPath, officerLoginUrl } from '../src/officer-session.ts'
import { fetchOfficerPosting, fetchOfficerPostings, fetchOfficerRoles, fetchOfficerList, fetchReasonExplanation, fetchReviewDetail, postDecision, postBulkDecision, postSupplementRequest } from '../src/api.ts'

test('session return paths remain on officer screens', () => {
  for (const path of ['https://example.test', '//example.test', '/apply', '/officer/login?returnTo=/officer']) assert.equal(officerReturnPath(path), '/officer')
  assert.equal(officerReturnPath('/officer/programs/4/applications/8?role=province'), '/officer/programs/4/applications/8?role=province')
  assert.equal(officerLoginUrl('/officer/programs/4'), '/officer/login?returnTo=%2Fofficer%2Fprograms%2F4')
})

test('legacy preview URLs always use the server and keep empty counts and lists empty', async () => {
  const originalWindow = globalThis.window
  const originalFetch = globalThis.fetch
  globalThis.window = { location: { search: '?mock=1' } } as Window & typeof globalThis
  const posting = { id: 1, builtin: true, application_count: 0, needs_check_count: 0 }
  const list = { rows: [], total: 0, role: { actions: [] }, columns: [], filters: { programs: [] },
    queues: { needs_check: 0, pass: 0, done: 0 } }
  const calls: string[] = []
  globalThis.fetch = async (input) => {
    const path = String(input)
    calls.push(path)
    if (path === '/api/officer/postings') return Response.json({ items: [posting] })
    if (path === '/api/officer/postings/1') return Response.json(posting)
    if (path.startsWith('/api/officer/applications?')) return Response.json(list)
    return new Response('{}', { status: 503 })
  }
  try {
    assert.deepEqual(await fetchOfficerPostings(), [posting])
    assert.deepEqual(await fetchOfficerPosting(1), posting)
    assert.deepEqual((await fetchOfficerList({ role: 'province' })).rows, [])
    assert.match(calls[2], /program=job_package/)
    await assert.rejects(fetchReasonExplanation(900001, 'province'))
    await assert.rejects(fetchReviewDetail(900001, 'province'))
    const decision = { role: 'province', decision: 'hold' as const, memo: 'test', expected_revision: 1 }
    await assert.rejects(postDecision(900001, decision))
    await assert.rejects(postBulkDecision({ ...decision, application_ids: [900001], expected_revisions: { 900001: 1 } }))
    await assert.rejects(postSupplementRequest(900001, [], 'province', 1))
    assert.equal(calls.length, 8)
    globalThis.fetch = async () => { throw new Error('offline') }
    await assert.rejects(fetchOfficerRoles(), /offline/)
    await assert.rejects(fetchOfficerList({ role: 'province' }), /offline/)
  } finally { globalThis.window = originalWindow; globalThis.fetch = originalFetch }
})
