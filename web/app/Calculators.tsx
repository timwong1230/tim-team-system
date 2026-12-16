"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { ArrowRight, Copy, Download, MessageCircle, RotateCcw } from "lucide-react";
import { api, download } from "./client";
import Inputs, { readInputs, type Catalog, type Page } from "./calculators/Inputs";
import Results, { type Report } from "./calculators/Results";
import s from "./calculators.module.css";

const tools = {
  cashflow: ["每月收支", "逐項填入港元金額，睇吓每月仲有幾多可以留作儲蓄同應急。", "計算現金流"],
  gap: ["保障缺口", "對照已有保單同四大保障目標，睇清楚邊類保障未夠。", "分析保障缺口"],
  medical: ["醫療融資", "頭 5 年儲蓄，第 6 年起每年提款交醫保。試算每年最少要儲幾多。", "計算最少年供"],
  pfin: ["保費融資", "比較銀行融資條件，試算首期、每月利息同唔同年份退保嘅淨值。", "試算保費融資"],
};

type Calculation = { body: ReturnType<typeof readInputs>; report: Report };

function ClientReport({ calculation }: { calculation: Calculation }) {
  const { body, report } = calculation;
  const section = useRef<HTMLElement>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);
  const preview = useRef<HTMLDetailsElement>(null);

  useEffect(() => {
    section.current?.focus({ preventScroll: true });
    section.current?.scrollIntoView({ block: "start" });
  }, []);

  async function save() {
    setSaving(true); setError("");
    try {
      await download("/calculators/pdf", body, `M2-${report.page}.pdf`);
    } catch (e) { setError((e as Error).message); }
    finally { setSaving(false); }
  }

  async function copy() {
    setError("");
    try {
      await navigator.clipboard.writeText(report.whatsapp);
      setCopied(true);
    } catch {
      if (preview.current) preview.current.open = true;
      setError("未能自動複製，請選取下方摘要再複製。");
    }
  }

  return <section ref={section} tabIndex={-1} aria-label="試算結果" className={`card ${s.report}`}>
    <h2>試算結果{body.client && ` · ${body.client}`}</h2>
    <Results report={report}/>
    <div className={s.share}>
      <button className="btn" onClick={save} disabled={saving}>
        <Download size={17}/>{saving ? "製作中…" : "下載 PDF"}
      </button>
      <button className="lightBtn" onClick={copy}><Copy size={17}/>{copied ? "已複製" : "複製摘要"}</button>
      <a className="lightBtn" target="_blank" rel="noopener noreferrer"
        href={`https://wa.me/?text=${encodeURIComponent(report.whatsapp)}`}><MessageCircle size={17}/>WhatsApp</a>
    </div>
    {error && <p role="alert">{error}</p>}
    <details ref={preview}>
      <summary>預覽 WhatsApp 摘要</summary>
      <p className={s.preview}>{report.whatsapp}</p>
    </details>
  </section>;
}

function Meeting({ page, catalog }: { page: Page; catalog: Catalog }) {
  const [title, intro, action] = tools[page];
  const [revision, setRevision] = useState(0);
  const [calculation, setCalculation] = useState<Calculation>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  function invalidate() {
    setCalculation(undefined); setError("");
  }
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const body = readInputs(page, catalog, new FormData(event.currentTarget));
    invalidate(); setBusy(true);
    try {
      const report = await api<Report>("/calculators", "POST", body);
      setCalculation({ body, report });
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  return <div className={`stack ${s.tool}`}>
    <header>
      <div className="between">
        <h1>{title}</h1>
        <button className="link" disabled={busy} onClick={() => {
          setRevision(revision + 1); invalidate();
        }}><RotateCcw size={16}/>清空重計</button>
      </div>
      <p className="sub">{intro}</p>
    </header>
    <form key={revision} className="card" autoComplete="off" onSubmit={submit} onChange={invalidate}>
      <fieldset disabled={busy}>
        <Inputs page={page} catalog={catalog} invalidate={invalidate}/>
        <div className={s.submit}>
          <span className="sub">只作本次試算，唔會寫入客戶紀錄。</span>
          <button className="btn" disabled={busy}>{busy ? "計算中…" : action}<ArrowRight size={17}/></button>
        </div>
        {error && <p role="alert">{error}</p>}
      </fieldset>
    </form>
    {calculation && <ClientReport calculation={calculation}/>}
  </div>;
}

export default function Calculators({ page }: { page: Page }) {
  const [catalog, setCatalog] = useState<Catalog>();
  const [attempt, setAttempt] = useState(0);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    api<Catalog>("/calculators/catalog").then(data => {
      if (active) setCatalog(data);
    }).catch((e: Error) => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [attempt]);
  if (error) return <div className="notice" role="alert">{error}
    <button onClick={() => { setError(""); setAttempt(attempt + 1); }}>重試</button>
  </div>;
  if (!catalog) return <div className="empty" role="status">載入試算工具…</div>;
  return <Meeting key={page} page={page} catalog={catalog}/>;
}
