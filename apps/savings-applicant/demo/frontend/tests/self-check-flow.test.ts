import assert from 'node:assert/strict'
import test from 'node:test'

import { SELF_CHECK_ITEMS } from '../src/forms/form2-model.ts'
import { answeredCount, choose, firstOpenStep, nextStep, previousStep, questionParts } from '../src/forms/self-check-flow.ts'

const items = SELF_CHECK_ITEMS

test('the wizard opens at the first unanswered question, or the summary when all are answered', () => {
  assert.equal(firstOpenStep({}, items), 0)
  assert.equal(firstOpenStep({ 1: '예', 2: '아니오', 4: '예' }, items), 2)
  const all = Object.fromEntries(items.map((item) => [item.no, '예'])) as Record<number, '예'>
  assert.equal(firstOpenStep(all, items), items.length)
})

test('steps stay inside the questions and the summary', () => {
  assert.equal(previousStep(0), 0)
  assert.equal(nextStep(items.length - 1, items), items.length)
  assert.equal(nextStep(items.length, items), items.length)
})

test('choosing the same answer again clears it, like unticking the sheet box', () => {
  const once = choose({}, 3, '예')
  assert.deepEqual(once, { 3: '예' })
  assert.deepEqual(choose(once, 3, '아니오'), { 3: '아니오' })
  assert.equal(choose(once, 3, '예')[3], undefined)
  assert.equal(answeredCount(choose(once, 3, '예'), items), 0)
  assert.equal(answeredCount({ 1: '예', 8: '아니오' }, items), 2)
})

test('question text is split for bold display without changing a single character', () => {
  for (const item of items) {
    assert.equal(questionParts(item.question).map((part) => part.text).join(''), item.question.replaceAll('**', ''))
  }
  assert.deepEqual(questionParts('귀하는 **전북** 거주자입니까?'), [
    { text: '귀하는 ', strong: false }, { text: '전북', strong: true }, { text: ' 거주자입니까?', strong: false },
  ])
})
