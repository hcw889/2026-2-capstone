import type { ApplicationFormGroup } from '../../api.ts'
import { EMPTY_INPUT, formInputSections } from './form-inputs.ts'

/**
 * 2 신청서 입력 내용 (묶음 B2). 신청자가 참여 신청서(서식1)에 쓴 값을 묶음별로 보인다.
 * 작성서식 PDF와 같은 값이며, 왼쪽 원본 서류를 띄운 채 가구원 수·전입일·취업일·사업장·계좌를 대조하려고 둔다.
 */
export default function ApplicationFormPanel({ groups }: { groups: readonly ApplicationFormGroup[] | undefined }) {
  const sections = formInputSections(groups)
  return <section className="panel" aria-labelledby="panel-form">
    <div className="panel__head"><h2 id="panel-form"><span className="panel__step">2</span>신청서 입력 내용<small>참여 신청서(서식1)</small></h2></div>
    {sections.length ? sections.map((section) => <details key={section.key} className="form-inputs" open>
      <summary>{section.label}{section.filled === 0 && <small className="muted"> {EMPTY_INPUT}</small>}</summary>
      <dl className="fields">{section.lines.map((line) => <div key={line.key}>
        <dt>{line.label}</dt><dd className={line.empty ? 'muted' : undefined}>{line.text}</dd>
      </div>)}</dl>
    </details>) : <p className="muted">신청서 입력 내용이 없습니다.</p>}
  </section>
}
