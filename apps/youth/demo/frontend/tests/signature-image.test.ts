import assert from 'node:assert/strict'
import test from 'node:test'
import { checkSignatureFile, inkBounds } from '../src/lib/signature-image.ts'

test('서명 파일은 JPEG와 PNG의 형식과 10MB 한도를 확인한다', () => {
  const jpeg = new Uint8Array([255, 216, 255])
  const png = new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10])
  const file = { size: 10 * 1024 * 1024, type: 'image/jpeg' }
  checkSignatureFile(file, jpeg)
  checkSignatureFile({ ...file, type: 'image/png' }, png)
  assert.throws(() => checkSignatureFile(file, png))
  assert.throws(() => checkSignatureFile({ ...file, size: file.size + 1 }, jpeg), /10MB/)
  assert.throws(() => checkSignatureFile({ ...file, size: 0 }, jpeg))
  assert.throws(() => checkSignatureFile({ ...file, type: '' }, new Uint8Array([0])))
})

test('빈 캔버스는 서명이 되지 않고 여러 획과 가장자리까지 포함한다', () => {
  const data = new Uint8ClampedArray(100 * 4)
  assert.equal(inkBounds(data, 10, false), null)
  data[7] = data[99 * 4 + 3] = 255
  assert.deepEqual(inkBounds(data, 10, false), { left: 1, top: 0, right: 9, bottom: 9 })
})

test('흰 종이를 투명하게 바꾸고 빈 이미지나 흐린 획은 받지 않는다', () => {
  const data = new Uint8ClampedArray(400)
  assert.equal(inkBounds(data.fill(255), 10, true), null)
  assert.equal(inkBounds(data.fill(230), 10, true), null)
  data.fill(255)
  for (let i = 20; i < 60; i++) data.fill(0, i * 4, i * 4 + 3)
  assert.deepEqual(inkBounds(data, 10, true), { left: 0, top: 2, right: 9, bottom: 5 })
  assert.equal(data[3], 0)
  assert.equal(data[83], 255)
})
