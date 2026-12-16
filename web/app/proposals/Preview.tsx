import type { ReactNode } from "react";
import s from "../proposals.module.css";

type Visual = {
  caption: string;
  cards: { label: string; value: string; sub: string }[];
  steps: { phase: string; title: string; body: string }[];
  value_table: { policy_year: number; age: number; withdraw_usd: number; av_end_usd: number; note: string }[];
};
type Section = {
  category: string; product_id: string; product_name: string; short: string;
  premium_display: string; premium_ok: boolean; premium_annual_hkd: number;
  cover_summary: string; meta_rows: [string, string][]; highlights: string[]; goals?: string[];
  promo?: { quarter: string; detail: string; first_year_display?: string; note?: string };
  visual?: Visual; angle_disclaimer?: string;
};
export type Plan = {
  title: string; client: { name: string; age: number; gender: string; occupation: string };
  total_annual_hkd: number; sections: Section[]; ready: boolean; gaps: string[]; whatsapp: string;
  illustration_ok?: boolean;
};

const amount = (value: number) => value.toLocaleString("en-HK", { maximumFractionDigits: 0 });

function Timeline({ visual }: { visual: Visual }) {
  return <>
    <div className={s.fields}>
      {visual.cards.map(card => <div className={s.metric} key={card.label}>
        <span>{card.label}</span><strong>{card.value}</strong>{card.sub}
      </div>)}
    </div>
    <ol className={s.timeline}>
      {visual.steps.map(step => <li key={step.title}>
        <span>{step.phase}</span><strong>{step.title}</strong>
        <p>{step.body}</p>
      </li>)}
    </ol>
    <div className={s.values} tabIndex={0} role="region" aria-label="重點年份戶口價值">
      <table>
        <caption>重點年份（USD）</caption>
        <thead><tr><th>年度</th><th>年齡</th><th>提款</th><th>期末價值</th><th>備註</th></tr></thead>
        <tbody>{visual.value_table.map(row => <tr key={row.policy_year}>
          <td>{row.policy_year}</td><td>{row.age}</td>
          <td>{row.withdraw_usd ? amount(row.withdraw_usd) : "—"}</td>
          <td>{amount(row.av_end_usd)}</td><td>{row.note}</td>
        </tr>)}</tbody>
      </table>
    </div>
    <p className="sub">{visual.caption}</p>
  </>;
}

export default function Preview({ plan, children }: { plan: Plan; children: ReactNode }) {
  const { client } = plan;
  return <>
    <div className={`card ${s.panel}`}>
      <div className={s.cover}>
        <div className="eyebrow">TIM TEAM · {plan.title}</div>
        <h2>{client.name}</h2>
        <p>{client.age} 歲 · {client.gender}{client.occupation && ` · ${client.occupation}`}
          {plan.illustration_ok && "（年齡及性別取自 PDF）"}</p>
        <span>{plan.ready ? "折扣前年供合計約" : "已知年保費小計（未齊）"}</span>
        <strong>HK${amount(plan.total_annual_hkd)}</strong>
      </div>
      {plan.sections.map(item => <div key={item.product_id} className={`between ${s.row}`}>
        <span>{item.short}</span>
        <strong>{item.premium_ok ? `HK$${amount(item.premium_annual_hkd)}` : "待補報價"}</strong>
      </div>)}
      {!plan.ready && <div className={s.note} role="status">
        <strong>補齊資料再預覽，就可以下載</strong>
        {plan.gaps.map(gap => <p key={gap}>{gap}</p>)}
      </div>}
      {children}
    </div>
    {plan.sections.map(item => <article key={item.product_id} className={`card ${s.panel}`}>
      <div>
        <div className="eyebrow">{item.category}</div>
        <h2>{item.product_name}</h2>
        <strong className={s.premium}>{item.premium_ok ? item.premium_display : "待補年保費"}</strong>
        <p className="sub">{item.cover_summary}</p>
      </div>
      <dl className={s.meta}>
        {item.meta_rows.map(([key, value]) => <div key={key}>
          <dt>{key}</dt><dd>{value}</dd>
        </div>)}
      </dl>
      {item.promo?.detail && <div className={s.note}>
        <strong>{item.promo.quarter} 保費折扣</strong>
        <p>{item.promo.detail}</p>
        {item.promo.first_year_display && <strong>{item.promo.first_year_display}</strong>}
        {item.promo.note && <p>{item.promo.note}</p>}
      </div>}
      {item.visual && <Timeline visual={item.visual}/>}
      {item.goals && <div>
        <strong>計劃目標</strong>
        <ul>{item.goals.map(goal => <li key={goal}>{goal}</li>)}</ul>
      </div>}
      <details open={!!item.visual}>
        <summary>計劃重點</summary>
        <ul>{item.highlights.map(text => <li key={text}>{text}</li>)}</ul>
      </details>
      {item.angle_disclaimer && <p className="sub">{item.angle_disclaimer}</p>}
    </article>)}
  </>;
}
