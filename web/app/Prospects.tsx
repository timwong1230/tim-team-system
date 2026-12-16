"use client";

import { useEffect, useState } from "react";
import { ChevronRight, ClipboardCheck, Search, UserPlus } from "lucide-react";
import { api, type Case } from "./client";
import type { Navigate } from "./page";
import { amount, normal, prospectYears, statuses } from "./Customers";
import s from "./customers.module.css";

type Props = { today: string; navigate: Navigate; cases: Case[]; refresh: () => Promise<void> };
type Period = { year: string; quarter: string };
const all: Period = { year: "", quarter: "" };
const tabs = { 做數: "簽單名單", 招募: "招募名單", history: "打卡紀錄" };
const total = (rows: Case[]) => amount(rows.reduce((sum, c) => sum + Math.round(c.fyc * 100), 0) / 100);

function PeriodFilters({ years, value, change, allowUnset }: {
  years: number[]; value: Period; change: (next: Period) => void; allowUnset?: boolean;
}) {
  return <>
    <select aria-label="年份" value={value.year} onChange={e => change({ ...value, year: e.target.value })}>
      <option value="">全部年份</option>
      {years.map(y => <option key={y} value={y}>{y} 年</option>)}
      {allowUnset && <option value="unset">未定年份</option>}
    </select>
    <select aria-label="季度" value={value.quarter} onChange={e => change({ ...value, quarter: e.target.value })}>
      <option value="">全部季度</option>
      {[1, 2, 3, 4].map(q => <option key={q} value={q}>Q{q}</option>)}
      {allowUnset && <option value="unset">未定季度</option>}
    </select>
  </>;
}

function groupCases(rows: Case[]) {
  const groups = new Map<string, Case[]>();
  for (const c of rows) {
    const label = `${c.year ? `${c.year} 年` : "未定年份"} · ${c.quarter ? `Q${c.quarter}` : "未定季度"}`;
    if (!groups.has(label)) groups.set(label, []);
    groups.get(label)!.push(c);
  }
  return [...groups].sort(([, [a]], [, [b]]) =>
    (b.year ?? 0) - (a.year ?? 0) || (a.quarter ?? 5) - (b.quarter ?? 5));
}

function CaseRows({ rows, navigate }: { rows: Case[]; navigate: Navigate }) {
  const [limit, setLimit] = useState(24);
  return <>
    {rows.slice(0, limit).map(c => <div key={c.case_id} className={s.prospect}>
      <button onClick={() => navigate("detail", c.case_id)}>
        <span className={s.identity}>
          <strong>{c.name}</strong>
          <small>{c.stage || "未填階段"} · {statuses[c.status] ?? c.status} · #{c.case_id.slice(0, 8)}</small>
        </span>
        {c.track === "做數" && <span>FYC {amount(c.fyc)}</span>}
        <ChevronRight size={17} className={s.chevron} />
      </button>
      <button className={s.secondary} aria-label={`幫 ${c.name} 打卡`} onClick={() => navigate("checkin", c.case_id)}>
        <ClipboardCheck size={16} />打卡
      </button>
    </div>)}
    {limit < rows.length && <button className={s.more} onClick={() => setLimit(limit + 24)}>顯示更多（餘下 {rows.length - limit} 宗）</button>}
  </>;
}

function Roster({ track, cases, today, navigate }: Pick<Props, "cases" | "today" | "navigate"> & { track: Case["track"] }) {
  const [period, setPeriod] = useState(all);
  const [query, setQuery] = useState("");
  const term = normal(query).replace(/^#/, "");
  const sales = track === "做數";
  const yearRows = cases.filter(c => c.track === track && (!period.year || String(c.year ?? "unset") === period.year));
  const rows = yearRows.filter(c =>
    (!period.quarter || String(c.quarter ?? "unset") === period.quarter) &&
    (!term || [c.name, c.case_id, c.customer_id, c.recruit_category ?? ""].some(v => normal(v).includes(term))));
  const yearLabel = period.year === "unset" ? "未定年份" : period.year ? `${period.year} 全年` : "全部年份";

  return <>
    <section className={s.panel} aria-label={tabs[track]}>
      <div className={s.filters}>
        <label className={s.search}>
          <Search size={18} />
          <input type="search" aria-label="搜尋姓名、編號或招募類別" placeholder={sales ? "搜尋姓名或編號" : "搜尋姓名、編號或類別"}
            value={query} onChange={e => setQuery(e.target.value)} />
        </label>
        <PeriodFilters years={prospectYears(today, cases)} value={period} change={setPeriod} allowUnset />
      </div>
      <div className={s.totals} role="status">
        <div><small>{yearLabel} · {yearRows.length} 宗</small>
          <strong>{sales ? `預計 FYC ${total(yearRows)}` : [1, 2, 3, 4, null].map(q => {
            const count = yearRows.filter(c => (c.quarter ?? null) === q).length;
            return q ? `Q${q} ${count}` : count ? `未定 ${count}` : "";
          }).filter(Boolean).join(" · ")}</strong>
        </div>
        {(term || period.quarter) && <div><small>篩選結果 · {rows.length} 宗</small>
          {sales && <strong>預計 FYC {total(rows)}</strong>}
        </div>}
        {(query || period.year || period.quarter) && <button className={s.link} onClick={() => { setPeriod(all); setQuery(""); }}>清除篩選</button>}
      </div>
    </section>
    {!rows.length && <p className={s.empty}>暫時冇符合條件嘅個案。</p>}
    {groupCases(rows).map(([label, group]) =>
      <details key={`${track}:${label}:${!!term}`} open className={`${s.panel} ${s.quarter}`}>
        <summary><strong>{label} · {group.length} 宗</strong>
          {sales && <span>FYC {total(group)}</span>}<ChevronRight size={18} />
        </summary>
        {sales ? <CaseRows rows={group} navigate={navigate} /> :
          [...new Set(group.map(c => c.recruit_category || "未分類"))].sort().map(category => {
            const members = group.filter(c => (c.recruit_category || "未分類") === category);
            return <section key={category}>
              <h2 className={s.category}>{category} · {members.length} 宗</h2>
              <CaseRows rows={members} navigate={navigate} />
            </section>;
          })}
      </details>)}
  </>;
}

type HistoryPage = {
  years: number[]; total: number; points: number;
  items: { id: string; case_id: string | null; name: string | null; act_date: string;
    outcome: string; points: number; note: string }[];
};

function History({ cases, navigate }: Pick<Props, "cases" | "navigate">) {
  const [period, setPeriod] = useState(all);
  const [offset, setOffset] = useState(0);
  const [retry, setRetry] = useState(0);
  const [data, setData] = useState<HistoryPage>();
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    let current = true;
    const params = new URLSearchParams({ offset: String(offset) });
    if (period.year) params.set("year", period.year);
    if (period.quarter) params.set("quarter", period.quarter);
    setLoading(true);
    setError("");
    api<HistoryPage>(`/checkins?${params}`).then(
      result => { if (current) setData(result); },
      err => { if (current) setError(err.message); },
    ).finally(() => { if (current) setLoading(false); });
    return () => { current = false; };
  }, [period, offset, retry, cases]);

  return <section className={`${s.panel} ${s.pad}`}>
    <h2>我嘅打卡紀錄</h2>
    <p className={s.muted}>按活動日期排列，只計有分數嘅打卡。其他跟進請到客戶時間線查看。</p>
    <div className={s.period}>
      <PeriodFilters years={data?.years ?? []} value={period} change={p => { setPeriod(p); setOffset(0); }} />
    </div>
    {loading ? <p role="status">載入打卡紀錄中…</p> : error ? <div role="alert">{error}
      <button className={s.link} onClick={() => setRetry(n => n + 1)}>重試</button>
    </div> : data && <>
      <strong role="status">{data.total ? `${data.total} 次打卡 · 共 ${data.points} 分` : "呢段時間未有打卡紀錄。"}</strong>
      {data.items.map(item => <article key={item.id} className={s.event}>
        <div className={s.header}>
          <strong>{item.outcome.replace(/ \(\d+分\)$/, "")}</strong>
          <span className={s.tag}>+{item.points} 分</span>
        </div>
        <div className={s.header}>
          <small>{item.act_date}</small>
          {item.case_id ? <button className={s.link} onClick={() => navigate("detail", item.case_id!)}>
            {item.name} · #{item.case_id.slice(0, 8)}<ChevronRight size={16} />
          </button> : <small>舊紀錄 · 未連結個案</small>}
        </div>
        {item.note && <p>{item.note}</p>}
      </article>)}
      {(offset > 0 || data.total > data.items.length) && <div className={s.header}>
        {offset > 0 && <button className={s.secondary} onClick={() => setOffset(Math.max(0, offset - 20))}>上一頁</button>}
        <small>{offset + 1}–{offset + data.items.length} / {data.total}</small>
        {offset + data.items.length < data.total && <button className={s.secondary} onClick={() => setOffset(offset + data.items.length)}>下一頁</button>}
      </div>}
    </>}
  </section>;
}

export default function Prospects(props: Props) {
  const [tab, setTab] = useState<keyof typeof tabs>("做數");
  return <div className={s.workspace}>
    <header className={s.header}>
      <div><h1>準客戶名單</h1><p className={s.muted}>只顯示你本人嘅個案同打卡紀錄。</p></div>
      <button className={s.primary} onClick={() => props.navigate("new")}><UserPlus size={18} />新增客戶</button>
    </header>
    <div className={s.tabs} role="group" aria-label="名單同打卡紀錄">
      {(Object.keys(tabs) as (keyof typeof tabs)[]).map(key =>
        <button key={key} aria-pressed={tab === key} onClick={() => setTab(key)}>{tabs[key]}</button>)}
    </div>
    {tab === "history" ? <History {...props} /> : <Roster {...props} track={tab} />}
  </div>;
}
