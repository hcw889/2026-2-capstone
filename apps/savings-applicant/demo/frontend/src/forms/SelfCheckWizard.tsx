/**
 * 문답형 자가진단(묶음 A5, 2026-12-16). 공개 서식1(코드 서식2)의 8문항을 하나씩 묻는다.
 *
 * 문구는 `SELF_CHECK_ITEMS`를 그대로 그린다. 답은 `onAnswers`로 올려 PDF 칸과 같은 값·같은 저장 경로를 쓴다.
 * 답을 골라도 저절로 다음 문항으로 넘기지 않는다. 자격 판단(부적격 사유)은 보이지 않는다.
 */
import { useEffect, useId, useRef, useState } from 'react'

import Icon from '../components/Icon.tsx'
import { SELF_CHECK_FOOTER, SELF_CHECK_ITEMS, type SelfCheckAnswers } from './form2-model.ts'
import { answeredCount, choose, firstOpenStep, nextStep, previousStep, questionParts } from './self-check-flow.ts'
import './self-check-wizard.css'

const ANSWERS = ['예', '아니오'] as const

function Question({ text }: { text: string }) {
  return <>{questionParts(text).map((part, index) => part.strong ? <strong key={index}>{part.text}</strong> : <span key={index}>{part.text}</span>)}</>
}

export default function SelfCheckWizard({ answers, onAnswers }: {
  answers: SelfCheckAnswers
  onAnswers: (next: SelfCheckAnswers) => void
}) {
  const items = SELF_CHECK_ITEMS
  const [step, setStep] = useState(() => firstOpenStep(answers, items))
  const headingRef = useRef<HTMLHeadingElement>(null)
  const moved = useRef(false)
  const id = useId()
  const count = answeredCount(answers, items)
  const item = items[step]

  // 이전·다음으로 옮겼을 때만 새 문항으로 초점을 옮긴다(처음 열 때는 초점을 가져가지 않는다).
  useEffect(() => {
    if (!moved.current) return
    headingRef.current?.focus({ preventScroll: true })
    headingRef.current?.scrollIntoView({ block: 'nearest' })
  }, [step])
  const go = (next: number) => { moved.current = true; setStep(next) }

  return (
    <section className="self-check" aria-label="자가진단 문답">
      <div className="self-check__progress">
        <span className="self-check__step">{item ? `문항 ${step + 1} / ${items.length}` : '답 확인'}</span>
        <span className="self-check__count">답한 문항 {count} / {items.length}</span>
        <span className="self-check__bar" aria-hidden="true"><span style={{ width: `${(count / items.length) * 100}%` }} /></span>
      </div>

      {item ? (
        <div className="self-check__card">
          <h3 id={`${id}-q`} ref={headingRef} tabIndex={-1} className="self-check__question">
            <span className="self-check__no">{item.no}.</span> <Question text={item.question} />
          </h3>
          {item.note && <p className="self-check__note">{item.note}</p>}
          {item.sublist && (
            <ul className={`self-check__sublist${item.sublistTwoCol ? ' self-check__sublist--two' : ''}`}>
              {item.sublist.map((line) => <li key={line}>{line}</li>)}
            </ul>
          )}
          <div className="self-check__answers" role="group" aria-labelledby={`${id}-q`}>
            {ANSWERS.map((answer) => {
              const selected = answers[item.no] === answer
              return (
                <button key={answer} type="button" aria-pressed={selected}
                  className={`self-check__answer${selected ? ' is-selected' : ''}`}
                  onClick={() => onAnswers(choose(answers, item.no, answer))}>
                  {selected && <Icon name="check" size={20} />}{answer}
                </button>
              )
            })}
          </div>
          <div className="self-check__nav">
            <button type="button" className="btn" disabled={step === 0} onClick={() => go(previousStep(step))}>
              <Icon name="chevronLeft" size={18} />이전 문항
            </button>
            <button type="button" className={`btn${answers[item.no] ? ' btn--primary' : ''}`} onClick={() => go(nextStep(step, items))}>
              {step === items.length - 1 ? '답 확인하기' : '다음 문항'}<Icon name="chevronRight" size={18} />
            </button>
          </div>
        </div>
      ) : (
        <div className="self-check__card">
          <h3 ref={headingRef} tabIndex={-1} className="self-check__question">고른 답을 확인해 주세요</h3>
          <ol className="self-check__summary">
            {items.map((row, index) => (
              <li key={row.no} className="self-check__summary-row">
                <span className="self-check__summary-text"><span className="self-check__no">{row.no}.</span> <Question text={row.question} /></span>
                <span className={`self-check__summary-answer${answers[row.no] ? '' : ' is-empty'}`}>{answers[row.no] ?? '답하지 않음'}</span>
                <button type="button" className="btn btn--quiet btn--small" onClick={() => go(index)}
                  aria-label={`${row.no}번 문항 ${answers[row.no] ? '고치기' : '답하기'}`}>
                  {answers[row.no] ? '고치기' : '답하기'}
                </button>
              </li>
            ))}
          </ol>
          <div className="self-check__footer">{SELF_CHECK_FOOTER.map((line) => <p key={line}>{line}</p>)}</div>
          <div className="self-check__nav">
            <button type="button" className="btn" onClick={() => go(items.length - 1)}>
              <Icon name="chevronLeft" size={18} />이전 문항
            </button>
          </div>
        </div>
      )}
    </section>
  )
}
