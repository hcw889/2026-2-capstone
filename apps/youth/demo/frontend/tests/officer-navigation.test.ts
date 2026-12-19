import assert from 'node:assert/strict'
import test from 'node:test'
import { routeHref } from '../src/navigation-url.ts'
import { createModernNavigationRegistration } from '../src/pages/officer/officer-navigation-context.ts'

test('보완 필터를 해제하면 새 주소에서 이전 상태가 빠진다', () => {
  const href = 'https://example.test/officer?queue=supplement&supplement_status=expired'
  Object.defineProperty(globalThis, 'window', { configurable: true, value: { location: { href } } })
  try {
    assert.equal(routeHref('/officer'), '/officer')
  } finally {
    Reflect.deleteProperty(globalThis, 'window')
  }
})

test('modern logout ownership lasts until the final drawer unmounts and cleanup is idempotent', () => {
  const counts: number[] = []
  const register = createModernNavigationRegistration((count) => counts.push(count))
  const first = register()
  const second = register()
  first()
  first()
  second()
  assert.deepEqual(counts, [1, 2, 1, 0])
  const next = register()
  next()
  assert.deepEqual(counts, [1, 2, 1, 0, 1, 0])
})
