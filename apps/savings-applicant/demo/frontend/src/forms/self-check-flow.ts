/**
 * 문답형 자가진단(2026-12-16, 묶음 A5)의 순서 계산. 화면은 SelfCheckWizard.tsx.
 *
 * 단계 번호 0..n-1은 문항, n은 답 요약이다. 답을 골라도 저절로 넘기지 않는다(A1과 같은 원칙).
 * 답 값과 문항 번호는 PDF 칸(self_check.N)과 같다.
 */
import type { SelfCheckAnswers, SelfCheckItem } from './form2-model.ts'

/** 처음 보일 단계: 답하지 않은 첫 문항, 모두 답했으면 요약. */
export function firstOpenStep(answers: SelfCheckAnswers, items: readonly SelfCheckItem[]): number {
  const index = items.findIndex((item) => answers[item.no] === undefined)
  return index < 0 ? items.length : index
}

export function nextStep(step: number, items: readonly SelfCheckItem[]): number {
  return Math.min(step + 1, items.length)
}

export function previousStep(step: number): number {
  return Math.max(step - 1, 0)
}

export function answeredCount(answers: SelfCheckAnswers, items: readonly SelfCheckItem[]): number {
  return items.filter((item) => answers[item.no] !== undefined).length
}

/** 같은 답을 다시 누르면 지운다(PDF 체크칸을 다시 눌러 끄는 것과 같다). */
export function choose(answers: SelfCheckAnswers, no: number, answer: '예' | '아니오'): SelfCheckAnswers {
  return { ...answers, [no]: answers[no] === answer ? undefined : answer }
}

export interface TextPart { text: string; strong: boolean }

/** 문항의 `**강조**` 표기를 굵은 글씨 구간으로 나눈다. 글자는 하나도 바꾸지 않는다. */
export function questionParts(question: string): TextPart[] {
  return question.split('**').map((text, index) => ({ text, strong: index % 2 === 1 })).filter((part) => part.text)
}
