import assert from 'node:assert/strict'
import test from 'node:test'
import { programTab, programTabs } from '../src/pages/officer/officer-shell-context.ts'
import { officerRoute, officerHome, officerReturnPath, officerLoginUrl, officerDestinationPath } from '../src/officer-session.ts'
import { fetchJobPosting, fetchOfficerPosting, fetchOfficerPostings, fetchOfficerRoles, fetchOfficerList, fetchReasonExplanation, fetchReviewDetail, postDecision, postBulkDecision, postSupplementRequest } from '../src/api.ts'

test('session return paths remain on officer screens', () => {
  for (const path of ['https://example.test', '//example.test', '/apply', '/officer/login?returnTo=/officer']) assert.equal(officerReturnPath(path), '/officer')
  assert.equal(officerReturnPath('/officer/programs/4/applications/8?role=province'), '/officer/programs/4/applications/8?role=province')
  assert.equal(officerLoginUrl('/officer/programs/4'), '/officer/login?returnTo=%2Fofficer%2Fprograms%2F4')
})

test('사업 관리와 취업패키지 로그인은 원래 링크를 유지한다', () => {
  for (const path of ['/officer', '/officer/programs', '/officer/programs/7?tab=info']) {
    const login = new URL(officerLoginUrl(path), 'https://example.test')
    assert.equal(officerDestinationPath(login), path)
  }
})

test('취업패키지는 사업 정보와 설정만 열고 관리 주소의 심사 탭 요청을 무시한다', () => {
  assert.deepEqual(programTabs(true).map(([key]) => key), ['settings', 'info'])
  for (const tab of [null, 'applications', 'review', 'info']) assert.equal(programTab(true, tab), 'info')
  assert.equal(programTab(true, 'settings'), 'settings')
  assert.equal(programTab(false, null), 'applications')
  assert.equal(programTab(false, 'applications'), 'applications')
  assert.ok(programTabs(false).some(([key]) => key === 'applications'))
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

test('담당자 홈과 예전 심사 링크는 취업패키지를 열고 사업 등록은 관리 화면에서 연다', () => {
  for (const path of ['/officer', '/officer/', '/officer/city/review/9', '/officer/criteria/job_package']) {
    assert.deepEqual(officerRoute(path), { screen: 'workspace', target: 'builtin' })
    assert.equal(officerHome(path), '/officer')
  }
  assert.deepEqual(officerRoute('/officer/programs'), { screen: 'list' })
  assert.deepEqual(officerRoute('/officer/programs/new'), { screen: 'new' })
  assert.equal(officerHome('/officer/programs/new'), '/officer/programs')
  assert.deepEqual(officerRoute('/officer/programs/5/city/review/9'), { screen: 'workspace', target: 5 })
  assert.deepEqual(officerRoute('/officer/programs/8/applications/3'), { screen: 'workspace', target: 8 })
})

test('담당자 전용 화면은 취업패키지 공고만 조회하고 다른 사업으로 대체하지 않는다', async () => {
  const originalFetch = globalThis.fetch
  const job = { id: 8, builtin: true }
  const other = { id: 1, builtin: false }
  try {
    globalThis.fetch = async (input) => {
      assert.equal(String(input), '/api/officer/postings?job_package_only=true')
      return Response.json({ items: [other, job] })
    }
    assert.deepEqual(await fetchJobPosting(), job)
    globalThis.fetch = async () => Response.json({ items: [other] })
    assert.equal(await fetchJobPosting(), null)
  } finally {
    globalThis.fetch = originalFetch
  }
})
