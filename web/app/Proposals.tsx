"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  Check, Copy, Download, FileText, RotateCcw, ShieldCheck, UserRound, Wallet,
} from "lucide-react";
import { api, download } from "./client";
import Preview, { type Plan } from "./proposals/Preview";
import s from "./proposals.module.css";

const groups = [
  ["medical", "medical", "醫療"], ["ci", "critical_illness", "危疾"],
  ["accident", "accident", "意外"], ["life", "life", "人壽"],
] as const;
type Group = typeof groups[number][0] | "saving";
type Product = {
  id: string; name: string; short: string; highlights: string[]; term_note: string;
  premium_source: string; note?: string; levels?: string[]; default_level?: string;
  deductibles?: number[]; default_deductible?: number; pay_terms?: number[];
  default_pay_term?: number; default_sa_usd?: number; default_sa_hkd?: number;
  currency?: string; default_annual_usd?: number; default_annual_hkd?: number;
};
type Catalog = Record<typeof groups[number][1] | "saving", Product[]> & {
  purposes: string[]; fx: number; max_pdf_bytes: number;
  plan_types: { id: string; name_short: string; blurb: string }[];
};
type Draft = Record<string, string | number>;

function readPdf(file: File, limit: number) {
  return new Promise<string>((resolve, reject) => {
    if (!file.size || file.size > limit) {
      reject(new Error(`請揀一份 ${limit / 1024 ** 2} MB 以內嘅 PDF。`));
      return;
    }
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1]);
    reader.onerror = () => reject(new Error("開唔到呢份 PDF，請重新揀檔案。"));
    reader.readAsDataURL(file);
  });
}

async function formDraft(form: HTMLFormElement, kind: string, limit: number) {
  const draft: Draft = { kind };
  for (const [key, value] of new FormData(form)) {
    if (value instanceof File) draft.pdf_base64 = await readPdf(value, limit);
    else if (key === "age" || /_(hkd|usd|pay_term|deductible)$/.test(key)) draft[key] = Number(value);
    else draft[key] = value;
  }
  return draft;
}

function Options({ group, product: p, catalog }: { group: Group; product: Product; catalog: Catalog }) {
  const upload = useRef<HTMLInputElement>(null);
  const usd = p.currency === "USD";
  return <>
    <div className={s.fields}>
      {p.levels && <label>保障級別
        <select name="medical_level" defaultValue={p.default_level}>
          {p.levels.map(level => <option key={level}>{level}</option>)}
        </select>
      </label>}
      {p.deductibles && <label>自付費（HKD）
        <select name="medical_deductible" defaultValue={p.default_deductible}>
          {p.deductibles.map(d => <option key={d} value={d}>{d ? d.toLocaleString("en-HK") : "無自付費"}</option>)}
        </select>
      </label>}
      {p.default_sa_usd && <label>保額（USD）
        <input type="number" name="ci_sa_usd" required min={15000} max={1500000} defaultValue={p.default_sa_usd}/>
      </label>}
      {p.default_sa_hkd && <label>保額（HKD）
        <input type="number" name={`${group}_sa_hkd`} required min={1} max={999999999} defaultValue={p.default_sa_hkd}/>
      </label>}
      {p.pay_terms && <label>供款年期
        <select name={`${group}_pay_term`} defaultValue={p.default_pay_term}>
          {p.pay_terms.map(term => <option key={term} value={term}>{term} 年</option>)}
        </select>
      </label>}
      {p.premium_source === "manual" && <label>報價年保費（HKD）
        <input type="number" name={`${group}_annual_hkd`} min={0} max={999999999} step="0.01" placeholder="待輸入"/>
      </label>}
      {group === "saving" && <>
        <label>儲蓄目標
          <select name="purpose">{catalog.purposes.map(goal => <option key={goal}>{goal}</option>)}</select>
        </label>
        {p.id !== "yingju5" && <label>年供（{p.currency}）
          <input type="number" name={usd ? "annual_usd" : "annual_hkd"} min={1} max={999999999}
            step="0.01" required defaultValue={usd ? p.default_annual_usd : p.default_annual_hkd}/>
        </label>}
      </>}
    </div>
    {p.id === "yingju5" && <div className={s.upload}>
      <label>上載官方利益說明 PDF
        <input name="pdf" ref={upload} type="file" accept=".pdf,application/pdf" required/>
      </label>
      <p className="sub">用美元 5 年供完整建議書（未加密、最多 {catalog.max_pdf_bytes / 1024 ** 2} MB、80 頁）。年齡、性別、年供及等額提款情景以文件為準。</p>
      <button className="link" type="button" onClick={() => {
        if (upload.current) {
          upload.current.value = "";
          upload.current.dispatchEvent(new Event("change", { bubbles: true }));
        }
      }}>清除檔案</button>
    </div>}
    <p className="sub">{p.note || p.term_note}</p>
    <details>
      <summary>產品重點</summary>
      <ul>{p.highlights.map(text => <li key={text}>{text}</li>)}</ul>
    </details>
  </>;
}

function Builder({ catalog, reset }: { catalog: Catalog; reset: () => void }) {
  const [kind, setKind] = useState("full_protection");
  const [selected, setSelected] = useState<Partial<Record<Group, Product>>>({
    medical: catalog.medical[0], ci: catalog.critical_illness[0],
    accident: catalog.accident[0], saving: catalog.saving[0],
  });
  const [result, setResult] = useState<{ plan: Plan; draft: Draft }>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [copyStatus, setCopyStatus] = useState("");
  const preview = useRef<HTMLElement>(null);
  const saving = kind === "saving";
  const choices = saving ? [["saving", "saving", "儲蓄"] as const] : groups;
  const picked = choices.filter(([group]) => selected[group]);

  function invalidate() {
    setResult(undefined);
    setError("");
    setCopyStatus("");
  }
  async function generate(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    invalidate();
    setBusy("preview");
    try {
      const draft = await formDraft(e.currentTarget, kind, catalog.max_pdf_bytes);
      const plan = await api<Plan>("/proposals/preview", "POST", draft);
      setResult({ plan, draft });
      requestAnimationFrame(() => {
        preview.current?.focus({ preventScroll: true });
        preview.current?.scrollIntoView({ block: "start" });
      });
    } catch (err) { setError((err as Error).message); }
    finally { setBusy(""); }
  }
  async function save() {
    if (!result) return;
    setBusy("pdf");
    setError("");
    try { await download("/proposals/pdf", result.draft, `${result.plan.title}.pdf`); }
    catch (err) { setError((err as Error).message); }
    finally { setBusy(""); }
  }
  async function copy() {
    if (!result) return;
    try {
      await navigator.clipboard.writeText(result.plan.whatsapp);
      setCopyStatus("已複製，可以貼去 WhatsApp。");
    } catch { setCopyStatus("請打開摘要，長按文字複製。"); }
  }

  return <div className={`${s.builder} stack`}>
    <div className="between">
      <h1>計劃書</h1>
      <button className="lightBtn" disabled={!!busy} onClick={reset}><RotateCcw size={16}/>重新填寫</button>
    </div>
    <div className={s.layout}>
      <form onSubmit={generate} onChange={invalidate} autoComplete="off">
        <fieldset className="stack" disabled={!!busy}>
          <section className={`card ${s.panel}`}>
            <div className={s.plans} role="group" aria-label="計劃類型">
              {catalog.plan_types.map(plan => <button key={plan.id} type="button"
                aria-pressed={kind === plan.id} onClick={() => {
                  if (plan.id !== kind) { invalidate(); setKind(plan.id); }
                }}>
                {plan.id === "saving" ? <Wallet size={19}/> : <ShieldCheck size={19}/>}
                {plan.name_short}
              </button>)}
            </div>
            <h2><UserRound size={19}/>客戶資料</h2>
            <div className={s.fields}>
              <label>姓名<input name="client_name" maxLength={24} placeholder="可用稱呼"/></label>
              <label>職業<input name="occupation" maxLength={30} placeholder="選填"/></label>
              <label>年齡<input name="age" type="number" min={0} max={80} required defaultValue={30}/></label>
              <label>性別<select name="gender"><option>女</option><option>男</option></select></label>
            </div>
          </section>
          <section className="card">
            <h2>{saving ? "儲蓄產品" : "保障組合"}</h2>
            <p className="sub">{catalog.plan_types.find(p => p.id === kind)?.blurb}</p>
            {choices.map(([group, category, title]) => {
              const product = selected[group];
              const list = catalog[category];
              return <div className={s.choice} key={group}>
                {!saving && <div className="between">
                  <label className={s.check}>
                    <input type="checkbox" checked={!!product}
                      onChange={e => setSelected({ ...selected, [group]: e.target.checked ? list[0] : undefined })}/>
                    {title}保險
                  </label>
                  {product && <span className={`badge ${product.premium_source === "table" ? "soon" : ""}`}>
                    {product.premium_source === "table" ? "自動查表" : "手動報價"}
                  </span>}
                </div>}
                {product && <>
                  <select aria-label={`${title}產品`} name={`${group}_id`} value={product.id}
                    onChange={e => setSelected({ ...selected, [group]: list.find(p => p.id === e.target.value) })}>
                    {list.map(p => <option key={p.id} value={p.id}>{p.name}</option>)}
                  </select>
                  <Options key={product.id} group={group} product={product} catalog={catalog}/>
                </>}
              </div>;
            })}
            {!picked.length && <p role="alert">請揀最少一項保障。</p>}
            {error && !result && <p role="alert">{error}</p>}
            <button type="submit" className={`btn ${s.generate}`} disabled={!picked.length || !!busy}>
              <FileText size={18}/>{busy === "preview" ? "產生緊預覽…" : "預覽計劃書"}
            </button>
          </section>
        </fieldset>
      </form>
      <section ref={preview} tabIndex={-1} className={`stack ${!result ? s.pending : ""}`} aria-label="計劃書預覽">
        {!result ? <div className={`card ${s.panel}`}>
          <div className="between">
            <h2><FileText size={19}/>已揀產品</h2>
            <span className="badge">{picked.length} 項</span>
          </div>
          {picked.map(([key,, title]) => <div key={key} className={`between ${s.row}`}>
            <span>{title}</span><strong>{selected[key]?.short}</strong>
          </div>)}
          <p className="sub">{saving ? "揀好儲蓄目標，預覽供款同提款安排。" : "未有報價都可以先預覽，補齊年保費就可以下載 PDF。"}</p>
        </div> : <Preview plan={result.plan}>
          {result.plan.ready && <>
            <div className={s.actions}>
              <button className="btn" disabled={!!busy} onClick={save}>
                <Download size={17}/>{busy === "pdf" ? "製作緊 PDF…" : "下載計劃書 PDF"}
              </button>
              <button className="lightBtn" onClick={copy}>
                {copyStatus.startsWith("已") ? <Check size={17}/> : <Copy size={17}/>}複製 WhatsApp 摘要
              </button>
            </div>
            {error && <p role="alert">{error}</p>}
            {copyStatus && <p role="status" className="sub">{copyStatus}</p>}
            <details>
              <summary>WhatsApp 摘要</summary>
              <p className={s.message}>{result.plan.whatsapp}</p>
            </details>
          </>}
        </Preview>}
        <p className="sub">參考匯率 US$1 ≈ HK${catalog.fx}。保障、保費及優惠以正式計劃書及條款為準，分紅非保證。資料只用作今次製表，唔會儲存。</p>
      </section>
    </div>
  </div>;
}

export default function Proposals() {
  const [catalog, setCatalog] = useState<Catalog>();
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let active = true;
    api<Catalog>("/proposals/catalog").then(value => { if (active) setCatalog(value); })
      .catch(err => { if (active) setError(err.message); });
    return () => { active = false; };
  }, [attempt]);
  if (error) return <div role="alert" className="notice">{error}
    <button onClick={() => { setError(""); setAttempt(attempt + 1); }}>重試</button>
  </div>;
  if (!catalog) return <p role="status">載入產品目錄中…</p>;
  return <Builder key={revision} catalog={catalog} reset={() => setRevision(revision + 1)}/>;
}
