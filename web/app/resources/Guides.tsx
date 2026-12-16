import { useState } from "react";
import { ChevronRight, Stethoscope } from "lucide-react";
import { api } from "../client";
import { normalize, root, SearchBox, Summary, useAction } from "./common";
import s from "../resources.module.css";

type Disease = {
  id: string; name_zh: string; name_en: string; keywords: string[]; description_zh: string; extra_reqs: string[];
  questions: { id: string; prompt: string; options: { label: string; value: string }[] }[];
};
type Result = {
  automatic: boolean; answers: [string, string][];
  scenarios: {
    id: string; label: string; note: string; summary: string;
    outcomes: { label: string; text: string; tone: string }[];
  }[];
};
export type Manual = { disclaimer: string; diseases: Disease[] };

function Points({ items }: { items: string[] }) {
  return <ul>{items.map((item, i) => <li key={i}>{item}</li>)}</ul>;
}

function Questions({ disease, back }: { disease: Disease; back: () => void }) {
  const [client, setClient] = useState("");
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [result, setResult] = useState<Result>();
  const [index, setIndex] = useState(-1);
  const { run, status, busy } = useAction();
  const scenario = result?.scenarios[index];
  return <>
    <form className={`card ${s.group}`} onSubmit={e => {
      e.preventDefault();
      void run(async () => {
        const next = await api<Result>(`${root}/underwriting`, "POST", { disease: disease.id, client, answers });
        setResult(next); setIndex(next.automatic ? 0 : -1);
      });
    }}>
      <div className="between">
        <div><h2>{disease.name_zh}</h2><p className="sub">{disease.name_en}</p></div>
        <button type="button" className="lightBtn" onClick={back}>換疾病</button>
      </div>
      {disease.description_zh && <p className={s.callout}>{disease.description_zh}</p>}
      <fieldset disabled={busy} className={s.group} onChange={() => setResult(undefined)}>
        <label>客戶稱呼（選填，用於摘要）<input value={client} autoComplete="off" maxLength={100}
          placeholder="例如：陳生" onChange={e => setClient(e.target.value)} /></label>
        {disease.questions.map((q, i) => <fieldset key={q.id} className={s.question}>
          <legend>{i + 1}. {q.prompt}</legend>
          {q.options.map(o => <label key={o.value} className={s.choice}>
            <input type="radio" name={q.id} value={o.value} required checked={answers[q.id] === o.value}
              onChange={() => setAnswers({ ...answers, [q.id]: o.value })} />{o.label}
          </label>)}
        </fieldset>)}
        <button className="btn"><Stethoscope size={18} />計核保參考結果</button>
      </fieldset>
      {status}
    </form>
    {result && <section className={`card ${s.group}`} aria-live="polite">
      <h2>對應核保情況</h2>
      {result.scenarios.length ? <>
        <p className="sub">{result.automatic ? "已按答案配對，請核對以下情況。" : "未能自動配對，請選擇最接近嘅情況。"}</p>
        {result.scenarios.map((item, i) => <label key={item.id} className={s.choice}>
          <input type="radio" name="scenario" checked={i === index} onChange={() => setIndex(i)} />{item.label}
        </label>)}
      </> : <p>暫時未有對應情況，請聯絡核保部。</p>}
      {scenario && <>
        <h2>各計劃參考結果</h2>
        <div className={s.outcomes}>
          {scenario.outcomes.map(item => <div key={item.label} data-tone={item.tone}>
            <small>{item.label}</small><strong>{item.text}</strong>
          </div>)}
        </div>
        {scenario.note && <p>{scenario.note}</p>}
        {!!disease.extra_reqs.length && <div><strong>可能附加要求</strong><Points items={disease.extra_reqs} /></div>}
        <details><summary>今次問答摘要</summary><Points items={result.answers.map(([q, a]) => `${q}：${a}`)} /></details>
        <p className="sub">只供內部參考，最終以 FWD 核保為準。</p>
      </>}
    </section>}
    {scenario && <Summary key={scenario.id} page="underwriting" initial={scenario.summary} client={client} />}
  </>;
}

export function Underwriting({ data }: { data: Manual }) {
  const [query, setQuery] = useState("");
  const [disease, setDisease] = useState<Disease>();
  const term = normalize(query);
  const items = data.diseases.filter(d => [d.id, d.name_zh, d.name_en, ...d.keywords].some(v => normalize(v).includes(term)));
  return <>
    <header><h1>常見疾病核保</h1><p className="sub">Medical Manual v2.0 · 2020 年 1 月 · 內部問症指引</p></header>
    <p className={s.warning}>{data.disclaimer}</p>
    {disease ? <Questions disease={disease} back={() => setDisease(undefined)} /> :
      <section className={`card ${s.group}`}>
        <SearchBox hint="搜尋疾病，例如高血壓、asthma" value={query} set={setQuery} />
        <p className="sub">{items.length ? `共 ${items.length} 項 · 揀選疾病開始問症` : "搵唔到相關疾病，請試其他關鍵字。"}</p>
        <div className={s.grid}>
          {items.map(item => <button className={s.disease} key={item.id} onClick={() => {
            setDisease(item); window.scrollTo(0, 0);
          }}>
            <span><strong>{item.name_zh}</strong><small>{item.name_en}</small></span><ChevronRight size={18} />
          </button>)}
        </div>
      </section>}
  </>;
}

type Gate = "entry" | "survival" | "cashflow" | "clawback";
type Block = {
  summary: string; highlights: string[]; ratio?: string; catchup?: string; normal_exit?: string; job_hop?: string;
  items?: { name: string; detail: string }[];
};
type Company = Record<Gate, Block> & {
  id: string; name: string; package: string; is_home: boolean; tagline: string;
  contract_label: string; allowance_range: string; best_for: string[];
};
export type Packages = {
  title: string; updated: string; disclaimer: string; companies: Record<string, Company>;
  gates: { id: Gate; name: string; question: string }[]; verdict_points: string[];
};

function Comparison({ block }: { block: Block }) {
  return <>
    <p>{block.summary}</p>
    {block.ratio && <p>對數：{block.ratio} · 追補：{block.catchup}</p>}
    {block.normal_exit && <p>一般離職：{block.normal_exit}</p>}
    {block.job_hop && <p>轉職同業：{block.job_hop}</p>}
    {block.items && <Points items={block.items.map(item => `${item.name}：${item.detail}`)} />}
    <Points items={block.highlights} />
  </>;
}

export function Recruit({ data }: { data: Packages }) {
  const home = data.companies.fwd;
  const competitors = Object.values(data.companies).filter(c => !c.is_home);
  const [selected, setSelected] = useState(competitors.map(c => c.id));
  const [prospect, setProspect] = useState("");
  const [summary, setSummary] = useState("");
  const { run, status, busy } = useAction();
  const companies = [home, ...selected.map(id => data.companies[id])];
  return <>
    <header><h1>{data.title}</h1><p className="sub">資料版本 {data.updated} · {data.disclaimer}</p></header>
    <section className={`card ${s.group}`}>
      <h2>{home.name} · {home.package}</h2>
      <p>{home.tagline}</p>
      <fieldset disabled={busy} className={s.row}>
        <legend>選擇對比公司</legend>
        {competitors.map(c => <label key={c.id} className={s.choice}>
          <input type="checkbox" checked={selected.includes(c.id)} onChange={e => {
            setSummary("");
            setSelected(e.target.checked ? [...selected, c.id] : selected.filter(id => id !== c.id));
          }} />{c.name}
        </label>)}
      </fieldset>
    </section>
    {!selected.length ? <p>請至少揀一間公司作對比。</p> : <>
      <div className={s.grid}>
        {companies.map(c => <article className={`card ${s.group}`} data-home={c.is_home} key={c.id}>
          <h2>{c.name}</h2>
          <strong>{c.package}</strong>
          <p className="sub">{c.tagline}</p>
          <dl>
            <dt>合約期</dt><dd>{c.contract_label}</dd>
            <dt>津貼</dt><dd>{c.allowance_range}</dd>
            <dt>對數</dt><dd>{c.survival.ratio}</dd>
          </dl>
        </article>)}
      </div>
      <h2>四大關卡</h2>
      {data.gates.map(gate => <details key={gate.id} className="card" open={gate.id === "entry"}>
        <summary>{gate.name} · {gate.question}</summary>
        <div className={s.grid}>{companies.map(c => <article key={c.id} className={s.inset} data-home={c.is_home}>
          <strong>{c.name} · {c.package}</strong>
          <Comparison block={c[gate.id]} />
        </article>)}</div>
      </details>)}
      <div className={s.grid}>
        <section className="card"><h2>面談重點</h2><Points items={data.verdict_points} /></section>
        <section className="card"><h2>FWD 適合邊類人？</h2><Points items={home.best_for} /></section>
      </div>
      <form className={`card ${s.group}`} onSubmit={e => {
        e.preventDefault();
        void run(async () => {
          const result = await api<{ summary: string }>(`${root}/recruit`, "POST", { companies: selected, prospect });
          setSummary(result.summary);
        });
      }}>
        <div className={s.row}>
          <label className={s.grow}>面談對象稱呼（選填）
            <input maxLength={100} autoComplete="off" value={prospect} disabled={busy} placeholder="例如：Alex"
              onChange={e => { setProspect(e.target.value); setSummary(""); }} />
          </label>
          <button className="btn" disabled={busy || !!summary}>產生面談摘要</button>
        </div>
        {status}
      </form>
      {summary && <Summary page="recruit" initial={summary} client={prospect} />}
    </>}
  </>;
}
