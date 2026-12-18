import type { OfficerList } from '../../api.ts'
import './job-support-summary.css'

const fmt = (value: number) => value.toLocaleString('ko-KR')
type Summary = NonNullable<OfficerList['first_come']>

export default function JobSupportSummary({ summary }: { summary: Summary }) {
  const { budget } = summary
  const over = budget.balance < 0
  return (
    <section className="job-support" aria-label="취업지원패키지 사업 전체 현황">
      <div className="job-support__header">
        <h3>사업 전체 현황</h3>
        <span>전북 전체 · 목록 필터와 무관</span>
      </div>
      <dl className="job-support__metrics">
        <div>
          <dt>접수 신청서</dt>
          <dd>{fmt(summary.applied)}건<small>신청 회차 합계 {fmt(summary.requested_cases)}건</small></dd>
        </div>
        <div>
          <dt>최종 선정 건수</dt>
          <dd>{fmt(summary.selected_cases)}건 <span>/ 목표 {fmt(summary.quota)}건</span>
            <small>{summary.selected_cases > summary.quota
              ? `목표보다 ${fmt(summary.selected_cases - summary.quota)}건 많음`
              : `목표까지 ${fmt(summary.remaining)}건`} · {summary.rate_percent}%</small>
          </dd>
        </div>
        <div>
          <dt>선정액</dt>
          <dd>{fmt(budget.selected_amount)}원<small>지원금 예산 {fmt(budget.support)}원</small></dd>
        </div>
        <div>
          <dt>{over ? '지원금 예산 초과' : '선정 후 잔액'}</dt>
          <dd className={over ? 'job-support__over' : undefined}>{fmt(Math.abs(budget.balance))}원
            <small>{over ? '예산을 확인해 주세요.' : '운영용역비 제외'}</small>
          </dd>
        </div>
      </dl>
      <details>
        <summary>항목별 건수와 예산 내역</summary>
        <p>신청서 한 장에서 면접비 2회와 사진비 1회를 선택하면 신청 회차는 총 3건입니다. 도·청년허브센터가 최종 선정한 신청서 {fmt(summary.selected)}건의 회차와 지급 예정액을 합산합니다. 실제 송금 여부는 별도로 확인해 주세요.</p>
        <table>
          <caption>취업지원패키지 항목별 지원 현황</caption>
          <thead><tr><th scope="col">지원 항목</th><th scope="col">신청</th><th scope="col">목표</th><th scope="col">선정</th><th scope="col">선정액</th></tr></thead>
          <tbody>
            {summary.items.map(item => (
              <tr key={item.item_type}>
                <th scope="row">{item.label}</th>
                <td>{fmt(item.requested_cases)}건</td><td>{fmt(item.target)}건</td>
                <td>{fmt(item.selected_cases)}건</td><td>{fmt(item.selected_amount)}원</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p>총사업비 {fmt(budget.total)}원 중 지원금은 {fmt(budget.support)}원, 운영용역비는 {fmt(budget.operations)}원입니다.</p>
      </details>
    </section>
  )
}
