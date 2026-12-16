"use client";

import { useState } from "react";
import { api } from "./client";
import s from "./customers.module.css";

type Other = {name:string; premium:number; rate:number};
type Estimate = {
  products: {key:string; label:string; effective:number; qsb:boolean}[];
  active:boolean; threshold:number; ytd:number; total:number; encoded:string;
  rows:{label:string; premium:number; fyc:number}[];
};
const money = (n:number) => `$${n.toLocaleString("en-HK", {maximumFractionDigits:2})}`;

export default function Commission({value, initial = "", summary}: {
  value?:number; initial?:string; summary?:string;
}) {
  const [amount, setAmount] = useState(value?.toString() ?? "");
  const [text, setText] = useState(initial);
  const [description, setDescription] = useState(summary);
  const [catalog, setCatalog] = useState<Estimate>();
  const [quote, setQuote] = useState<Estimate>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const saved = description ? JSON.parse(text) : {};
  const others: Other[] = Array.isArray(saved._other) ? saved._other : [];

  async function calculate(data?:FormData) {
    setError("");
    setBusy(true);
    try {
      const premiums: Record<string,number> = {};
      const custom: Other[] = [];
      if (data && catalog) {
        for (const {key} of catalog.products) {
          const n = Number(data.get(`premium_${key}`));
          if (n) premiums[key] = n;
        }
        for (let i=0; i<Math.max(3, others.length); i++) {
          const name = String(data.get(`other_${i}`) ?? "").trim();
          const premium = Number(data.get(`amount_${i}`)), rate = Number(data.get(`rate_${i}`));
          if (!name && !premium && !rate) continue;
          if (!name || !premium || !rate) throw new Error("請填齊其他產品嘅名稱、年繳保費及佣金。");
          custom.push({name,premium,rate});
        }
        if (!custom.length && !Object.keys(premiums).length) throw new Error("請填寫最少一項年繳保費。");
      }
      const result = await api<Estimate>("/commission","POST",{premiums,others:custom});
      setCatalog(result);
      if (data) setQuote(result);
    } catch (err) { setError((err as Error).message); }
    finally { setBusy(false); }
  }

  function apply() {
    if (!quote) return;
    if (text.trim() && !description && !window.confirm("套用產品組合會取代手填嘅建議產品，確認繼續？")) return;
    setText(quote.encoded);
    setDescription(quote.rows.map(r => `${r.label} ${money(r.premium)}`).join(" · "));
    setAmount(String(quote.total));
    setQuote(undefined); setCatalog(undefined);
  }

  return <>
    <label>預計 FYC（HK$）<input type="number" inputMode="decimal" name="fyc" min="0" step="0.01"
      placeholder="0" value={amount} onChange={e => setAmount(e.target.value)}/></label>
    {description ? <div>
      <input type="hidden" name="selling_products" value={text}/>
      <strong>建議產品</strong><p>{description}</p>
      <button type="button" className={s.link} onClick={() => {
        if (window.confirm("清除產品組合，保留現有預計 FYC？")) {
          setDescription(undefined); setText(""); setCatalog(undefined); setQuote(undefined);
        }
      }}>改為手填產品</button>
    </div> : <label>建議產品（選填）<textarea name="selling_products" rows={2} value={text} onChange={e => setText(e.target.value)}/></label>}
    {!catalog ? <button className={s.secondary} disabled={busy} type="button" onClick={() => calculate()}>
      {busy ? "載入中…" : "按年繳保費試算 FYC"}
    </button> : <fieldset disabled={busy} className={s.panel} onChange={() => { setQuote(undefined); setError(""); }}>
      <div className={s.header}>
        <h2>熱賣產品 · 年繳保費</h2>
        <button type="button" className={s.link} onClick={() => { setCatalog(undefined); setQuote(undefined); setError(""); }}>取消試算</button>
      </div>
      <p className={s.info}>個人 YTD FYC {money(catalog.ytd)} · {catalog.active ? "★ 已包括 Extra 10%" : `達 ${money(catalog.threshold)} 啟用 Extra 10%`}</p>
      <div className={s.pair}>
        {catalog.products.map(p => <label key={p.key}>{p.label} · {Number((p.effective*100).toFixed(3))}% {p.qsb && catalog.active && "★"}
          <input type="number" inputMode="decimal" min="0" step="0.01" name={`premium_${p.key}`} placeholder="0" defaultValue={saved[p.key]}/>
        </label>)}
      </div>
      <h2>其他產品</h2>
      <p className={s.muted}>首年佣金可以輸入 25 或 0.25（即 25%）。</p>
      {Array.from({length:Math.max(3,others.length)}, (_,i) => <div key={i}>
        <label>產品名稱 {i+1}<input name={`other_${i}`} maxLength={120} defaultValue={others[i]?.name}/></label>
        <div className={s.pair}>
          <label>年繳保費<input type="number" min="0" step="0.01" name={`amount_${i}`} defaultValue={others[i]?.premium}/></label>
          <label>首年佣金<input type="number" min="0" max="100" step="any" name={`rate_${i}`} defaultValue={others[i]?.rate}/></label>
        </div>
      </div>)}
      <button type="button" className={s.secondary} onClick={e => calculate(new FormData(e.currentTarget.form!))}>計算預計 FYC</button>
      {quote && <div className={s.info} role="status">
        {quote.rows.map((r,i) => <p key={i}>{r.label} · FYC {money(r.fyc)}</p>)}
        <button type="button" className={s.primary} onClick={apply}>套用 FYC {money(quote.total)}</button>
      </div>}
    </fieldset>}
    {catalog && <input type="hidden" name="commission_pending" value="1"/>}
    {error && <p className={s.error} role="alert">{error}</p>}
  </>;
}
