"use client";

import { useState } from "react";
import {
  ArrowRight, CalendarDays, ChartNoAxesCombined, ChevronRight, CircleCheck,
  ClipboardCheck, Send, Sparkles, Target, UserPlus,
} from "lucide-react";
import { api, type Case, type Overview, type User } from "./client";
import type { Navigate } from "./page";

type Props = { cases: Case[]; overview: Overview; navigate: Navigate };
const money = (n: number) => `$${n.toLocaleString("en-HK", { maximumFractionDigits: 0 })}`;
const day = (value: string) => Date.parse(value) / 86400000;

function Progress({ overview, navigate }: { overview: Overview; navigate?: Navigate }) {
  const m = overview.metrics;
  return <section className="card progressCard">
    <div className="between"><h2><Target size={19}/>MDRT 進度</h2>
      {navigate && <button className="link" onClick={() => navigate("plan")}>試算 <ChevronRight size={15}/></button>}
    </div>
    <div className="progress">
      <div className="ring" style={{ background: `conic-gradient(var(--teal) ${Math.max(0,m.mdrt_pct)}%, var(--tint) 0)` }}>
        <strong>{Math.floor(m.mdrt_pct)}%</strong>
      </div>
      <div><strong>{money(m.mdrt_progress)}</strong><p>目標 {money(m.mdrt_target)}</p>
        <span>{m.mdrt_remaining ? `尚欠 ${money(m.mdrt_remaining)}` : "已達標"}</span></div>
    </div>
    <div className="twoStats"><div>本月 FYC<b>{money(m.mtd_fyc)}</b></div><div>全年 FYC<b>{money(m.ytd_fyc)}</b></div></div>
  </section>;
}

function Tips({ overview, navigate }: { overview: Overview; navigate?: Navigate }) {
  return <section className="card tips">
    <h2><Sparkles size={19}/>AI Tim · 今日建議</h2>
    {overview.tips.map((t, i) => <article key={i}>
      <strong>{t.subject}</strong>
      <small>{t.reason}</small><p>{t.action}</p>
    </article>)}
    {navigate && <button className="link" onClick={() => navigate("coach")}>問 AI Tim <ArrowRight size={15}/></button>}
  </section>;
}

export function Home({ cases, overview, navigate, user }: Props & { user: User }) {
  const [future, setFuture] = useState(false);
  const { today, metrics } = overview;
  const scheduled = cases.filter(c => c.status === "open" && c.next_date && day(c.next_date) <= day(today)+7)
    .sort((a, b) => a.next_date!.localeCompare(b.next_date!));
  const due = scheduled.filter(c => c.next_date! <= today);
  const later = scheduled.filter(c => c.next_date! > today);
  const late = due.filter(c => c.next_date! < today).length;
  const displayed = future ? later : due;
  return <>
    <header className="hero">
      <div className="eyebrow">今日行動中心</div>
      <h1>你好，{user.username}</h1>
      <div className="heroStats">
        <div><b>{late}</b>逾期</div><div><b>{due.length-late}</b>今日到期</div><div><b>{later.length}</b>未來 7 日</div>
      </div>
    </header>
    <div className="dashboard">
      <div className="stack">
        <section className="card agenda">
          <div className="between"><h2><CalendarDays size={19}/>跟進事項</h2>
            <button className="link" onClick={() => navigate("new")}><UserPlus size={16}/>新增客戶</button>
          </div>
          <div className="tabs">
            <button aria-pressed={!future} onClick={() => setFuture(false)}>今日及逾期 <b>{due.length}</b></button>
            <button aria-pressed={future} onClick={() => setFuture(true)}>未來 7 日 <b>{later.length}</b></button>
          </div>
          {!displayed.length && <div className="empty"><CircleCheck/>{future ? "未來 7 日未有安排" : "今日冇待辦跟進"}</div>}
          {displayed.map(c => <article key={c.case_id} className="task">
            <button className="taskTitle" onClick={() => navigate("detail", c.case_id)}>
              <span className="initial" data-recruit={c.track === "招募"}>{Array.from(c.name)[0]}</span>
              <span><strong>{c.name}</strong><small>{c.track} · {c.stage || "未填階段"} · #{c.case_id.slice(0, 8)}</small></span>
              <span className={`badge ${future ? "soon" : c.next_date! < today ? "late" : ""}`}>
                {future ? c.next_date!.slice(5) : c.next_date! < today ? `逾期 ${day(today)-day(c.next_date!)} 日` : "今日到期"}
              </span>
            </button>
            <div className="taskBody"><p>{c.next_action}</p>
              <button className="lightBtn" onClick={() => navigate("checkin", c.case_id)}><ClipboardCheck size={16}/>記錄結果</button>
            </div>
          </article>)}
          <button className="allCases link" onClick={() => navigate("list")}>查看全部個案<ArrowRight size={16}/></button>
        </section>
        <section className="card week">
          <div className="between"><h2><ChartNoAxesCombined size={19}/>本週活動</h2><span>{metrics.wk_score} 分</span></div>
          <p><strong>{metrics.wk_count}</strong> / {metrics.wk_min} 次打卡</p>
          <div className="ticks">{Array.from({ length: metrics.wk_min }, (_, i) =>
            <i key={i} className={i < metrics.wk_count ? "complete" : ""}/>)}</div>
        </section>
      </div>
      <div className="stack"><Progress overview={overview} navigate={navigate}/><Tips overview={overview} navigate={navigate}/></div>
    </div>
  </>;
}

export function Sales({ cases, overview, navigate }: Props) {
  const [stuckOnly, setStuckOnly] = useState(false);
  const open = cases.filter(c => c.status === "open" && c.track === "做數");
  const stale = (c: Case) => c.updated_at && c.stage &&
    day(overview.today) - day(new Date(Date.parse(c.updated_at)+8*3600000).toISOString().slice(0,10)) >= overview.stall_days;
  const selected = stuckOnly ? open.filter(stale) : open;
  const sum = (rows: Case[]) => rows.reduce((n,c) => n + Math.max(0,c.fyc),0);
  const groups = overview.stages.map(stage => {
    const rows = selected.filter(c => (c.stage ? overview.stages.includes(c.stage) ? c.stage : "其他階段" : "未填階段") === stage);
    return { stage, rows, value: sum(rows) };
  }).filter(g => g.rows.length);
  const max = Math.max(1, ...groups.map(g => g.value));
  return <div className="stack">
    <h1>銷售進度</h1>
    <section className="card">
      <div className="between"><div><p className="sub">進行中 · {selected.length} 宗預計 FYC</p><h1>{money(sum(selected))}</h1></div>
        <button className="lightBtn" aria-pressed={stuckOnly} onClick={() => setStuckOnly(!stuckOnly)}>
          {stuckOnly ? "顯示全部" : `可能卡關 · ${open.filter(stale).length}`}
        </button>
      </div>
      <p className="sub">已填階段並至少 {overview.stall_days} 日未更新嘅個案會標為可能卡關。金額只計正數。</p>
      {!groups.length && <div className="empty">冇符合條件嘅個案</div>}
      {groups.map(g => <details key={g.stage} className="salesGroup">
        <summary><div className="between"><strong>{g.stage} · {g.rows.length} 宗</strong><b>{money(g.value)}</b><ChevronRight size={17}/></div>
          <div className="bar"><i style={{width:`${100*g.value/max}%`}}/></div>
        </summary>
        {g.rows.map(c => <button key={c.case_id} onClick={() => navigate("detail",c.case_id)}>
          {c.name} · #{c.case_id.slice(0,8)} {stale(c) && " · 可能卡關"}<span>{money(c.fyc)}</span><ChevronRight size={16}/>
        </button>)}
      </details>)}
    </section>
  </div>;
}

export function Team({ overview }: { overview: Overview }) {
  return <div className="stack"><h1>團隊總覽</h1>
    <p className="sub">按今日及逾期跟進排序，只顯示團隊摘要。</p>
    {overview.team.length === 0 && <p>未有團隊成員。</p>}
    {overview.team.map(row => <section className="card teamRow" key={row.username}>
      <h2><span className="initial">{row.username[0]}</span>{row.username}</h2>
      <div>待跟進<b>{row.due} 宗</b></div><div>可能卡關<b>{row.stalled} 宗</b></div>
      <div>本週活動<b>{row.activities} 次</b></div><div>預計 FYC<b>{money(row.pipeline)}</b></div>
      <div>MDRT 進度<b>{money(row.mdrt)}</b></div>
    </section>)}
  </div>;
}

export function Plan({ overview }: { overview: Overview }) {
  const [average, setAverage] = useState(Math.round(overview.average || 10000));
  const [rate, setRate] = useState(Number((overview.rate || 20).toFixed(1)));
  const [months, setMonths] = useState(3);
  const valid = average >= 0.01 && rate > 0 && rate <= 100 && months >= 1 && months <= 12 && Number.isInteger(months);
  const sales = Math.ceil(overview.metrics.mdrt_remaining / average);
  const meetings = Math.ceil(sales * 100 / rate);
  return <div className="stack"><h1>MDRT 試算</h1>
    <div className="dashboard">
      <section className="card planner">
        <h2>每星期要見幾多人？</h2>
        <label>平均每單預計 FYC（HK$）<input type="number" min="0.01" value={average || ""} onChange={e => setAverage(+e.target.value)}/></label>
        <label>會面至成交率（%）<input type="number" min="0.1" max="100" step="0.1" value={rate || ""} onChange={e => setRate(+e.target.value)}/></label>
        <label>剩餘月數<input type="number" min="1" max="12" value={months || ""} onChange={e => setMonths(+e.target.value)}/></label>
        {valid ? <div className="twoStats" aria-live="polite">
          <div>成交<b>{sales} 單</b></div><div>總會面<b>{meetings} 次</b></div>
          <div>每週會面<b>{Math.ceil(meetings * 12 / (52 * months))} 次</b></div>
        </div> : <p role="alert">請輸入正數，成交率最多 100%，月份為 1 至 12 嘅整數。</p>}
        <p className="sub">平均 FYC {overview.average ? "參考已成交個案" : "用示例值"}，成交率{overview.rate ? "參考近 90 日簽單及見面比例" : "用示例值"}。假設 FYC 與 MDRT credit 1:1，每月 52/12 星期，結果只供規劃。</p>
      </section>
      <Progress overview={overview}/>
    </div>
  </div>;
}

export function Coach({ overview }: { overview: Overview }) {
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [messages, setMessages] = useState<{ q: string; a: string }[]>([]);
  async function ask(q: string) {
    if (!q.trim() || busy) return;
    setBusy(true);
    try {
      const { answer } = await api<{answer:string}>("/coach", "POST", {question:q});
      setMessages(old => [{q,a:answer}, ...old]); setQuestion("");
    } catch (e) { setMessages(old => [{q,a:(e as Error).message}, ...old]); }
    finally { setBusy(false); }
  }
  return <div className="stack"><h1>AI Tim</h1>
    <div className="dashboard">
      <section className="card chat">
        <h2><Sparkles size={20}/>想由邊度開始？</h2>
        <p className="sub">本機教練模式 · 按你嘅業績同跟進紀錄提供建議，唔會傳送至外部 AI 或代你改資料。</p>
        <div className="suggestions">{["今日優先做咩？","本週活動","MDRT 進度","未來 7 日"].map(q =>
          <button key={q} className="lightBtn" disabled={busy} onClick={() => ask(q)}>{q}</button>)}</div>
        <form onSubmit={e => {e.preventDefault(); void ask(question);}}>
          <input aria-label="問題" value={question} onChange={e => setQuestion(e.target.value)} maxLength={1000} placeholder="問 AI Tim…"/>
          <button className="btn" aria-label="送出" disabled={busy || !question.trim()}><Send size={18}/></button>
        </form>
        <div aria-live="polite">{busy && "整理資料中…"}
          {messages.map(({q,a}, i) => <article key={i}><strong>{q}</strong><p>{a}</p></article>)}
        </div>
      </section>
      <Tips overview={overview}/>
    </div>
  </div>;
}
