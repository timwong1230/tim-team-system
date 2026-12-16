import { useRef, useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import s from "../calculators.module.css";

export type Page = "cashflow" | "gap" | "medical" | "pfin";
type Item = { id: string; label: string };
type Plan = {
  id: string; short: string; note: string; levels: string[]; deductibles: number[];
  default_level: string; default_deductible: number; max_age: number;
};
type Bank = { id: string; name: string; rate: number; ltv_pct: number; recommended: boolean };
export type Catalog = {
  income: Item[]; expenses: Item[]; types: string[]; pillars: string[];
  plans: Plan[]; product: string; banks: Bank[]; banks_note: string;
  illustration: { product: string; base_premium_usd: number }; scenarios: Record<string, string>;
};

export function readInputs(page: Page, catalog: Catalog, fields: FormData) {
  const base = { page, client: String(fields.get("client")).trim() };
  const number = (name: string) => Number(fields.get(name));
  switch (page) {
    case "cashflow":
      return { ...base, values: Object.fromEntries(
        [...catalog.income, ...catalog.expenses].map(({ id }) => [id, number(id)]),
      ) };
    case "gap":
      return {
        ...base, monthly_income: number("income"),
        targets: Object.fromEntries(catalog.pillars.filter(type => fields.get(type)).map(type => [type, number(type)])),
        policies: fields.getAll("policy").map(id => ({
          保單類型: fields.get(`type-${id}`), 保險公司: fields.get(`company-${id}`),
          保額: number(`cover-${id}`), 保費: number(`premium-${id}`),
        })),
      };
    case "medical":
      return {
        ...base, start_age: number("age"), end_age: number("end"), gender: fields.get("gender"),
        plan_id: fields.get("plan"), level: fields.get("level"), deductible: number("deductible"),
        inflation_pct: number("inflation"),
      };
    case "pfin":
      return {
        ...base, premium_usd: number("premium"), bank_id: fields.get("bank"),
        interest_rate_pct: number("rate"), ltv_pct: number("ltv"), scenario: fields.get("scenario"),
        apply_promotion: fields.has("promotion"),
      };
  }
}

function Amount({ name, label, placeholder = "0" }: { name: string; label: string; placeholder?: string }) {
  return <label>{label}
    <input name={name} type="number" inputMode="numeric" min={0} max={1e12} placeholder={placeholder} />
  </label>;
}

function Cashflow({ catalog }: { catalog: Catalog }) {
  return <div className={s.ledger}>
    {[catalog.income, catalog.expenses].map((items, index) =>
      <section key={index}>
        <h2>{index ? "每月支出" : "每月收入"}<small>HKD</small></h2>
        {items.map(item => <Amount key={item.id} name={item.id} label={item.label} />)}
      </section>)}
  </div>;
}

function Gap({ catalog, invalidate }: { catalog: Catalog; invalidate: () => void }) {
  const [rows, setRows] = useState([0, 1]);
  const next = useRef(2);
  const [revision, setRevision] = useState(0);
  return <>
    <div className="between">
      <h2>保障目標</h2>
      <button className="link" type="button" onClick={() => {
        setRevision(revision + 1); invalidate();
      }}>按月入重設</button>
    </div>
    <p className="sub">留空就按月入推算：人壽約 10 倍年薪、危疾 4 倍、意外 3 倍，設有最低保額。醫療預設 100 萬港元。</p>
    <div className={s.four} key={revision}>
      {catalog.pillars.map(type => <Amount key={type} name={type} label={type} placeholder="自動推算" />)}
    </div>
    <h2>已有保單 <small>HKD</small></h2>
    {rows.map((id, i) => <div className={s.policy} key={id}>
      <input type="hidden" name="policy" value={id} />
      <div className={`between ${s.full}`}>
        <strong>保單 {i + 1}</strong>
        <button type="button" className="link" aria-label={`刪除保單 ${i + 1}`} onClick={() => {
          setRows(rows.filter(row => row !== id)); invalidate();
        }}><Trash2 size={16}/>刪除</button>
      </div>
      <label>類型<select name={`type-${id}`} defaultValue={catalog.pillars[id] ?? catalog.pillars[0]}>
        {catalog.types.map(type => <option key={type}>{type}</option>)}
      </select></label>
      <label>保險公司<input name={`company-${id}`} placeholder="可留空" maxLength={60}/></label>
      <Amount name={`cover-${id}`} label="保額" />
      <Amount name={`premium-${id}`} label="每月保費" />
    </div>)}
    {rows.length < 40 && <button className="lightBtn" type="button" onClick={() => {
      setRows([...rows, next.current++]); invalidate();
    }}><Plus size={16}/>加多一份保單</button>}
  </>;
}

function Medical({ catalog }: { catalog: Catalog }) {
  const [plan, setPlan] = useState(catalog.plans[0]);
  return <>
    <h2>醫保計劃</h2>
    <div className={s.three}>
      <label>產品<select name="plan" value={plan.id}
        onChange={event => setPlan(catalog.plans[event.target.selectedIndex])}>
        {catalog.plans.map(p => <option key={p.id} value={p.id}>{p.short}</option>)}
      </select></label>
      <label>保障級別<select name="level" key={plan.id} defaultValue={plan.default_level}>
        {plan.levels.map(level => <option key={level}>{level}</option>)}
      </select></label>
      <label>自付費（港元）<select name="deductible" key={plan.id} defaultValue={plan.default_deductible}>
        {plan.deductibles.map(n => <option key={n} value={n}>{n ? n.toLocaleString("en-HK") : "無自付費"}</option>)}
      </select></label>
    </div>
    <p className="sub">{plan.note}</p>
    <h2>試算假設</h2>
    <div className={s.four}>
      <label>實歲（18–60）<input name="age" type="number" inputMode="numeric" min={18} max={60} defaultValue={30} required /></label>
      <label>性別<select name="gender"><option>男</option><option>女</option></select></label>
      <label>試算至（70–{plan.max_age} 歲）<input name="end" type="number" inputMode="numeric"
        key={plan.max_age} min={70} max={plan.max_age} defaultValue={plan.max_age} required /></label>
      <label>年通脹（0–5%）<input name="inflation" type="number" inputMode="decimal" min={0} max={5} step={0.01} defaultValue={3} required /></label>
    </div>
    <p className="sub">儲蓄：{catalog.product}。醫保按年齡調整標準保費，再加通脹，唔分吸煙習慣。非正式報價。</p>
  </>;
}

function Financing({ catalog }: { catalog: Catalog }) {
  const [bank, setBank] = useState(catalog.banks.find(b => b.recommended) ?? catalog.banks[0]);
  return <>
    <h2>{catalog.illustration.product}</h2>
    <div className={s.two}>
      <label>一次過保費（美元）<input name="premium" type="number" inputMode="numeric" min={50000} max={5000000}
        defaultValue={catalog.illustration.base_premium_usd} required /></label>
      <label>紅利情景<select name="scenario">
        {Object.entries(catalog.scenarios).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
      </select></label>
    </div>
    <label className={s.check}><input type="checkbox" name="promotion" defaultChecked />套用示意保費折扣（4%／6%／8%）</label>
    <h2>融資銀行</h2>
    <p className="sub">{catalog.banks_note}</p>
    <div className={s.banks}>
      {catalog.banks.map(b => <label key={b.id} className={s.bank}>
        <input type="radio" name="bank" value={b.id} checked={bank.id === b.id} onChange={() => setBank(b)}/>
        {b.name}<small>年息 {b.rate.toFixed(2)}% · 成數 {b.ltv_pct}%</small>
      </label>)}
    </div>
    <div key={bank.id} className={s.two}>
      <label>預估年息（0–15%）<input name="rate" type="number" inputMode="decimal" min={0} max={15} step={0.01} defaultValue={bank.rate} required /></label>
      <label>貸款成數（50–95%）<input name="ltv" type="number" inputMode="decimal" min={50} max={95} step={0.01} defaultValue={bank.ltv_pct} required /></label>
    </div>
    <p className="sub">揀另一間銀行會重設年息同成數，可自行修改做壓力測試。銀行未必接受呢款保單，請先核對。</p>
  </>;
}

export default function Inputs({ page, catalog, invalidate }: { page: Page; catalog: Catalog; invalidate: () => void }) {
  return <>
    <div className={s.two}>
      <label>客戶稱呼（可留空）<input name="client" placeholder="例如：陳太" maxLength={60} /></label>
      {page === "gap" && <Amount name="income" label="每月收入（港元）" />}
    </div>
    {page === "cashflow" && <Cashflow catalog={catalog} />}
    {page === "gap" && <Gap catalog={catalog} invalidate={invalidate} />}
    {page === "medical" && <Medical catalog={catalog} />}
    {page === "pfin" && <Financing catalog={catalog} />}
  </>;
}
