import { useState } from "react";
import s from "../calculators.module.css";

type Cash = { income: number; expense: number; cashflow: number; hint: string };
type Cover = { 保單類型: string; 已有保額: number; 建議保額: number; 保障缺口: number; "已保障%": number };
type Gap = {
  total_have: number; total_gap: number; total_prem: number;
  summary: { ready: number; total: number };
  pillars: (Cover & { status: "ok" | "short" | "missing"; status_label: string })[];
  gaps: (Cover & { 現有月保費: number; 保單數: number })[];
};
type Medical = {
  medical_plan: string; product_name: string; current_hkd: number; annual_prem_usd: number;
  annual_prem_hkd: number; fx: number; total_5yr_hkd: number; total_5yr_usd: number;
  floor_applied: boolean; funding_prem_usd: number; min_plan_floor_usd: number;
  first_withdraw_age: number; end_age: number; n_withdraw_years: number; growth_rate: number;
  total_medical_withdraw_hkd: number; peak_medical_hkd: number; inflation: number;
  withdrawals: { age: number; policy_year: number; premium_hkd: number; withdraw_usd: number }[];
};
type Year = {
  year: number; total_sv_usd: number; net_sv_usd: number; cumulative_interest_usd: number;
  net_profit_usd: number; leveraged_irr_pct: number; non_leveraged_irr_pct: number;
};
type Financing = {
  bank: { name: string; rate_details: string; ltv_description: string; setup_fee_description: string; promotion_period: string };
  product: string; fx: number; disclaimer: string; years: Year[]; focus_years: Year[];
  summary: {
    initial_outlay_usd: number; initial_outlay_hkd: number; day1_guaranteed_cv_usd: number;
    loan_usd: number; leverage_ratio: number; discount_usd: number; setup_fee_usd: number;
    levy_usd: number; monthly_interest_usd: number; monthly_interest_hkd: number;
    annual_interest_usd: number; annual_interest_rate_pct: number; ltv_ratio: number;
  };
};
export type Report = { whatsapp: string } & (
  { page: "cashflow"; result: Cash } | { page: "gap"; result: Gap } |
  { page: "medical"; result: Medical } | { page: "pfin"; result: Financing }
);

const amount = new Intl.NumberFormat("en-HK", { maximumFractionDigits: 0 });
const hkd = (n: number) => `HK$${amount.format(n)}`;
const usd = (n: number) => `US$${amount.format(n)}`;
const pct = (n: number) => `${n.toFixed(2)}%`;

function Metrics({ items }: { items: [string, string][] }) {
  return <dl className={s.metrics}>
    {items.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
  </dl>;
}

function CashResults({ data }: { data: Cash }) {
  const max = Math.max(data.income, data.expense);
  return <>
    <div className={s.lead}>每月現金流
      <strong className={data.cashflow < 0 ? s.loss : s.gain}>{hkd(data.cashflow)}</strong>
    </div>
    {[data.income, data.expense].map((n, i) => <div key={i}>
      <div className="between"><span>{i ? "總支出" : "總收入"}</span><strong>{hkd(n)}</strong></div>
      <div className={s.track}><i style={{ width: `${100 * n / max}%`, background: i ? "var(--amber)" : "var(--teal)" }} /></div>
    </div>)}
    <p className={s.note}>{data.hint}</p>
  </>;
}

function GapResults({ data }: { data: Gap }) {
  return <>
    <div className={s.lead}>四大保障缺口總額<strong>{hkd(data.total_gap)}</strong></div>
    <Metrics items={[
      ["四大保障達標", `${data.summary.ready} / ${data.summary.total}`],
      ["四類已有保障", hkd(data.total_have)], ["每月保費（全部）", hkd(data.total_prem)],
    ]} />
    <div className={s.two}>
      {data.gaps.map(row => {
        const pillar = data.pillars.find(p => p.保單類型 === row.保單類型);
        return <section key={row.保單類型} className={s.cover} data-status={pillar?.status}>
          <div className="between">
            <strong>{row.保單類型}</strong>
            {pillar && <b>{pillar.status_label} · {row["已保障%"]}%</b>}
          </div>
          {pillar && <div className={s.track}><i style={{ width: `${Math.min(100, row["已保障%"])}%` }} /></div>}
          <p>已有 {hkd(row.已有保額)}{pillar && ` ／ 目標 ${hkd(row.建議保額)}`}</p>
          {pillar && <strong>尚差 {hkd(row.保障缺口)}</strong>}
          <p className="sub">{row.保單數} 份保單 · 每月 {hkd(row.現有月保費)}</p>
        </section>;
      })}
    </div>
    <p className="sub">四類保障各計一項。已有保額達目標八成就列為達標，缺口仍按完整目標計。建議保額只供參考，實際需要視乎家庭責任及負債。</p>
  </>;
}

function MedicalResults({ data }: { data: Medical }) {
  const [all, setAll] = useState(false);
  const ages = [data.first_withdraw_age, 50, 65, 80, data.end_age];
  return <>
    <div className={s.lead}>最少年供 · 連續儲 5 年
      <strong>{usd(data.annual_prem_usd)}</strong>
      約 {hkd(data.annual_prem_hkd)}／年 · 匯率 {data.fx}
    </div>
    <p>{data.medical_plan}</p>
    <p>首 5 年自行繳交醫保，同時供款到「{data.product_name}」。由 {data.first_withdraw_age} 歲起，每年提款交醫保，直至 {data.end_age} 歲。</p>
    {data.floor_applied && <p className={s.note}>模型估算年供 {usd(data.funding_prem_usd)}，已調高至計劃最低年供 {usd(data.min_plan_floor_usd)}。</p>}
    <Metrics items={[
      ["現時醫保年繳", hkd(data.current_hkd)], ["5 年總供款", usd(data.total_5yr_usd)],
      ["折合港元", hkd(data.total_5yr_hkd)], ["提款年期", `${data.n_withdraw_years} 年`],
      ["最高一年醫保", hkd(data.peak_medical_hkd)], ["提款期間醫保總額", hkd(data.total_medical_withdraw_hkd)],
    ]}/>
    <div className="between">
      <h2>第 6 年起提款</h2>
      <button className="lightBtn" onClick={() => setAll(!all)}>{all ? "只睇重點年份" : "睇全部年份"}</button>
    </div>
    <div className={s.scroll} tabIndex={0}>
      <table aria-label="醫保提款表"><thead><tr><th>年齡</th><th>保單年度</th><th>醫保 HKD</th><th>提款 USD</th></tr></thead>
        <tbody>{data.withdrawals.filter(w => all || ages.includes(w.age)).map(w =>
          <tr key={w.age}><td>{w.age}</td><td>{w.policy_year}</td><td>{amount.format(w.premium_hkd)}</td><td>{amount.format(w.withdraw_usd)}</td></tr>)}</tbody>
      </table>
    </div>
    <p className="sub">按年齡及 {pct(data.inflation * 100)} 通脹估算。提款期模型滾存假設 {pct(data.growth_rate * 100)}，並非保證回報或正式報價。實際紅利及退保價值可能低至零。</p>
  </>;
}

function FinancingResults({ data }: { data: Financing }) {
  const [all, setAll] = useState(false);
  const { summary: m, bank } = data;
  const year10 = data.years.find(y => y.year === 10);
  return <>
    <div className={s.lead}>首日自付本金
      <strong>{usd(m.initial_outlay_usd)}</strong>
      約 {hkd(m.initial_outlay_hkd)} · 匯率 {data.fx}
    </div>
    <p>{data.product} · {bank.name} · 年息 {pct(m.annual_interest_rate_pct)}</p>
    <Metrics items={[
      ["每月利息", usd(m.monthly_interest_usd)], ["每月利息約", hkd(m.monthly_interest_hkd)],
      ["第 10 年退保扣貸後", year10 ? usd(year10.net_sv_usd) : "—"],
      ["首日保證現金價值", usd(m.day1_guaranteed_cv_usd)], [`貸款（${pct(m.ltv_ratio * 100)}）`, usd(m.loan_usd)],
      ["槓桿倍數", `${m.leverage_ratio.toFixed(2)}×`], ["保費折扣", usd(m.discount_usd)],
      ["設立費", usd(m.setup_fee_usd)], ["保費徵費", usd(m.levy_usd)],
    ]}/>
    <div className="between">
      <h2>退保試算 · USD</h2>
      <button className="lightBtn" onClick={() => setAll(!all)}>{all ? "只睇重點年份" : "睇全部年份"}</button>
    </div>
    <div className={s.scroll} tabIndex={0}>
      <table aria-label="保費融資年度表"><thead><tr>
        {["年度", "退保價值", "扣貸後淨值", "累計利息", "淨利潤", "槓桿 IRR", "純保單 IRR"].map(label => <th key={label}>{label}</th>)}
      </tr></thead><tbody>
        {(all ? data.years : data.focus_years).map(y => <tr key={y.year}>
          <td>{y.year}</td><td>{amount.format(y.total_sv_usd)}</td><td>{amount.format(y.net_sv_usd)}</td>
          <td>{amount.format(y.cumulative_interest_usd)}</td>
          <td className={y.net_profit_usd < 0 ? s.loss : s.gain}>{amount.format(y.net_profit_usd)}</td>
          <td>{pct(y.leveraged_irr_pct)}</td><td>{pct(y.non_leveraged_irr_pct)}</td>
        </tr>)}
      </tbody></table>
    </div>
    <p className="sub">淨利潤已扣首日自付本金同累計利息。模型會將非正回報或計唔到嘅 IRR 列作 0%，唔代表無虧損。</p>
    <details>
      <summary>銀行條款快照</summary>
      <p>利率：{bank.rate_details}</p><p>成數：{bank.ltv_description}</p>
      <p>設立費：{bank.setup_fee_description}</p><p>優惠期：{bank.promotion_period || "未列明"}</p>
    </details>
    <p className={s.note}>{data.disclaimer}</p>
  </>;
}

export default function Results({ report }: { report: Report }) {
  switch (report.page) {
    case "cashflow": return <CashResults data={report.result} />;
    case "gap": return <GapResults data={report.result} />;
    case "medical": return <MedicalResults data={report.result} />;
    case "pfin": return <FinancingResults data={report.result} />;
  }
}
