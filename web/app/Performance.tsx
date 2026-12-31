"use client";

import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { Activity, Copy, Medal, Trophy, Users } from "lucide-react";
import { api, type User } from "./client";
import s from "./performance.module.css";

type Member = {
  username: string; mdrt: number; recruit: number; year_score: number; q1: number;
  monthly: Record<string, number>; mdrt_prior: boolean;
};
type Week = {
  start: string; end: string; pool: number; sponsored: boolean; winners: string[]; report?: string;
  rows: { username: string; wk_score: number; wk_count: number; eligible: boolean }[];
};
type Coach = {
  username: string; ytd: number; wk_count: number; wk_score: number; open_count: number;
  due: { date: string; progress: string; action: string; overdue: number }[];
};
type Data = {
  today: string; team_sc: number; calculated: number | null; manual: boolean; recruit: number; year_score: number;
  targets: {
    mdrt: number; mdrt_year: string; recruit: number; minimum: number; penalty: number; q1: number; skipped: string[];
    challenge_year: number; q1_prize: number; mdrt_prize: number; mdrt_prior: string[];
    recruit_min_policies: number; recruit_bonus: { count: number; amount: number }[];
  };
  members: Member[]; current: Week; previous: Week; coach: Coach[] | null;
};
type Props = { user: User; page: "dashboard" | "ranking" };
type View = { data: Data; me: string };

const money = (n: number) => `$${n.toLocaleString("en-HK", { maximumFractionDigits: 2 })}`;
const percent = (n: number, goal: number) => Math.max(0, Math.min(100, n / goal * 100));
const months = (today: string) => Array.from({ length: 12 }, (_, i) => `${today.slice(0, 4)}-${String(i+1).padStart(2, "0")}`);

function Month({ today, value, change }: { today: string; value: string; change: (m: string) => void }) {
  return <label className={s.month}>月份
    <select value={value} onChange={e => change(e.target.value)}>
      {months(today).map(m => <option key={m}>{m}</option>)}
    </select>
  </label>;
}

function Bar({ n, goal, gold = false }: { n: number; goal: number; gold?: boolean }) {
  return <div className={s.track} aria-hidden="true">
    <i className={gold ? s.gold : undefined} style={{ width: `${percent(n, goal)}%` }}/>
  </div>;
}

function Row({ rank, username, mine, value, badge, children }: {
  rank: number; username: string; mine: boolean; value: string; badge?: string; children: ReactNode;
}) {
  return <li className={s.row} data-mine={mine}>
    <span className={s.position} data-rank={rank}>{rank}</span>
    <div className={s.content}>
      <div className={s.line}>
        <strong>{username}</strong>
        {mine && <small className="badge soon">我</small>}
        {badge && <small className="badge">{badge}</small>}
        <b className={s.amount}>{value}</b>
      </div>
      {children}
    </div>
  </li>;
}

function Board({ title, caption, children, empty }: {
  title: string; caption: string; children: ReactNode; empty: boolean;
}) {
  return <section className={`card ${s.board}`}>
    <h2><Medal size={20}/>{title}</h2>
    <p className="sub">{caption}</p>
    {empty ? <p className="empty">暫時未有排名資料。</p> : <ol>{children}</ol>}
  </section>;
}

function Summary({ data }: { data: Data }) {
  return <div className={s.totals}>
    <div className={s.banner}>
      <span className="eyebrow">TEAM SC · YTD</span>
      <strong>{money(data.team_sc)}</strong>
      <small>{data.manual ? "經理設定" : "成員 YTD 加總"} · 截至 {data.today}</small>
    </div>
    <div className="card"><h2><Users size={18}/>全年招募</h2><strong>{data.recruit} 人</strong></div>
    <div className="card"><h2><Activity size={18}/>全年活動</h2><strong>{data.year_score} 分</strong></div>
  </div>;
}

function MDRT({ data, me }: View) {
  const t = data.targets;
  return <Board title={`${t.mdrt_year} MDRT 暫時進度`} empty={!data.members.length}
    caption={`計劃 bonus 同其他可計入額 · 目標 ${money(t.mdrt)} · 首位完成 MDRT 有 ${money(t.mdrt_prize)} · 之前做過 MDRT 唔計${t.mdrt_prior.length ? `（${t.mdrt_prior.join("、")}）` : ""} · 每人每年招募 ${t.recruit} 人`}>
    {[...data.members].sort((a,b) => b.mdrt-a.mdrt).map((m,i) =>
      <Row key={m.username} rank={i+1} username={m.username} mine={me === m.username}
        value={money(m.mdrt)} badge={m.mdrt_prior ? "往績 MDRT · 不計" : m.mdrt >= t.mdrt ? "MDRT 達標" : undefined}>
        <div className={s.dual}>
          <div>
            <p className="between"><span>MDRT · {Math.floor(percent(m.mdrt,t.mdrt))}%</span>
              {m.mdrt < t.mdrt && <span>尚欠 {money(t.mdrt-m.mdrt)}</span>}</p>
            <Bar n={m.mdrt} goal={t.mdrt} gold/>
          </div>
          <div>
            <p className="between"><span>招募{m.recruit >= t.recruit && "達標"} · {m.recruit} / {t.recruit} 人</span>
              <span>活動 {m.year_score} 分</span></p>
            <Bar n={m.recruit} goal={t.recruit}/>
          </div>
        </div>
      </Row>)}
  </Board>;
}

function Weekly({ data, me }: View) {
  const [period, setPeriod] = useState<"current" | "previous" | "coach">("current");
  const { minimum, penalty, skipped } = data.targets;
  const week = period === "previous" ? data.previous : data.current;
  const scale = Math.max(minimum, week.rows[0]?.wk_score ?? 0);
  return <>
    <div className={s.switcher}>
      <button aria-pressed={period === "current"} onClick={() => setPeriod("current")}>本週排行</button>
      <button aria-pressed={period === "previous"} onClick={() => setPeriod("previous")}>上週結算</button>
      {data.coach && <button aria-pressed={period === "coach"} onClick={() => setPeriod("coach")}>經理視圖</button>}
    </div>
    {period === "coach" ? <CoachView data={data}/> : <>
      <div className={s.banner}>
        <span className="eyebrow">{week.start} 至 {week.end}</span>
        <strong>獎金池 {money(week.pool)}</strong>
        <p>{week.winners.length ? `${period === "current" ? "暫時領先" : "上週 MVP"}：${week.winners.join("、")}` : "暫未有合資格嘅 MVP"}
          {week.sponsored && " · Tim 贊助"}</p>
      </div>
      <Board title="每週挑戰" empty={!week.rows.length}
        caption={`逢星期日 23:59 結算。少過 ${minimum} 次，每人罰 ${money(penalty)}。最高分同事平分獎金，冇人罰款就由 Tim 贊助 ${money(penalty)}。Tim 唔計獎罰${skipped.length ? `，暫時唔計 ${skipped.join("、")}` : ""}。`}>
        {week.rows.map((r,i) => <Row key={r.username} rank={i+1} username={r.username} mine={me === r.username}
          value={`${r.wk_score} 分`} badge={week.winners.includes(r.username) ? "MVP" : undefined}>
          <Bar n={r.wk_score} goal={scale}/>
          <p className="between"><span>活動 {r.wk_count} / {minimum} 次</span>
            {!r.eligible ? <span>不計獎罰</span> : r.wk_count >= minimum ? <span className={s.good}>達標</span>
              : <span className={s.short}>欠 {minimum-r.wk_count} 次</span>}</p>
        </Row>)}
      </Board>
    </>}
  </>;
}

function CoachView({ data }: { data: Data }) {
  const [pick, setPick] = useState("");
  const members = data.coach ?? [];
  const eligible = new Set(data.current.rows.filter(r => r.eligible).map(r => r.username));
  const short = (r: Coach) => eligible.has(r.username) && r.wk_count < data.targets.minimum;
  const month = data.today.slice(0,7);
  const byName = new Map(data.members.map(r => [r.username, r]));
  return <section className={`card ${s.coach}`}>
    <h2>團隊卡案 · 今日及逾期</h2>
    <p className="sub">{members.filter(r => r.due.length).length} 位同事，共 {members.reduce((sum,r) => sum+r.due.length,0)} 宗卡案 · 欠活動 {members.filter(short).length} 人</p>
    <label>揀同事
      <select value={pick} onChange={e => setPick(e.target.value)}>
        <option value="">全隊</option>
        {members.map(m => <option key={m.username}>{m.username}</option>)}
      </select>
    </label>
    {!members.length && <p className="empty">未有成員。</p>}
    {members.filter(r => !pick || r.username === pick).map(r => {
      const m = byName.get(r.username)!;
      return <details key={`${pick}:${r.username}`} open={!!pick}>
        <summary>{r.username} · {r.due.length} 宗卡案
          {!!r.due[0]?.overdue && ` · 最長逾期 ${r.due[0].overdue} 日`}
          {short(r) && <span className={s.short}> · 欠 {data.targets.minimum-r.wk_count} 次</span>}
        </summary>
        <p>本週 {r.wk_score} 分 · 活動 {r.wk_count} 次 · 本月 FYC {money(m.monthly[month] ?? 0)}</p>
        <p className="sub">YTD {money(r.ytd)} · 全年活動 {m.year_score} 分 · 進行中 {r.open_count} 宗</p>
        {r.due.map((item,i) => <p key={i} className={s.case}>
          {item.date} · {item.overdue ? `逾期 ${item.overdue} 日` : "今日到期"} · {item.progress} · {item.action}
        </p>)}
      </details>;
    })}
  </section>;
}

function Monthly({ data, me }: View) {
  const [month, setMonth] = useState(data.today.slice(0,7));
  const rows = data.members.map(m => ({ ...m, amount: m.monthly[month] ?? 0 })).sort((a,b) => b.amount-a.amount);
  const top = rows[0]?.amount ?? 0;
  return <>
    <div className={s.banner}>
      <div className="between">
        <span className="eyebrow">團隊 MTD FYC</span>
        <Month today={data.today} value={month} change={setMonth}/>
      </div>
      <strong>{money(rows.reduce((n,m) => n+m.amount,0))}</strong>
      <p>{top > 0 ? `月冠：${rows[0].username} · ${money(top)}` : "暫未有月冠"}</p>
    </div>
    <Board title={`${month} 每月業績`} empty={!rows.length}
      caption="按 MTD_Comp_FYC（Completion）排名，唔計已提交但未完成嘅業績。進度條以本月最高金額或 $20,000 較高者為準。">
      {rows.map((m,i) => <Row key={m.username} rank={i+1} username={m.username} mine={me === m.username}
        value={money(m.amount)} badge={!i && top > 0 ? "月冠" : undefined}>
        <Bar n={m.amount} goal={Math.max(20000,top)} gold/>
        <p>全年招募 {m.recruit} 人 · 活動 {m.year_score} 分</p>
      </Row>)}
    </Board>
  </>;
}

function recruitBonus(count: number, table: { count: number; amount: number }[]) {
  if (count <= 0) return 0;
  const capped = Math.min(count, 6);
  return table.find(row => row.count === capped)?.amount ?? 0;
}

function RecruitBonusTable({ data }: { data: Data }) {
  return <table className={s.bonus}>
    <thead><tr><th>合資格新入職營業員數目</th><th>招募者總獎金</th></tr></thead>
    <tbody>{data.targets.recruit_bonus.map(row =>
      <tr key={row.count}>
        <td>{row.count >= 6 ? "6 個或以上新招募" : `${row.count} 個新招募`}</td>
        <td>{money(row.amount)}</td>
      </tr>)}</tbody>
  </table>;
}

function Goals({ data, me, recruit }: View & { recruit: boolean }) {
  const t = data.targets;
  const goal = recruit ? t.recruit : t.q1;
  const rows = data.members.map(m => ({ ...m, value: recruit ? m.recruit : m.q1 })).sort((a,b) => b.value-a.value);
  return <>
    <Board title={recruit ? "招募龍虎榜" : `${t.challenge_year} Q1 VA Challenge`} empty={!rows.length}
      caption={recruit
        ? `${t.challenge_year} Recruitment Challenge · 新入職同事最少交 ${t.recruit_min_policies} 張單先計入`
        : `${t.challenge_year} 年 1 月 1 日至 3 月 31 日 · 首位完成 ${money(t.q1)} FYC 有 ${money(t.q1_prize)} · 首位以官方業績報告最先達標為準`}>
      {rows.map((m,i) => <Row key={m.username} rank={i+1} username={m.username} mine={me === m.username}
        value={recruit ? `${m.value} / ${goal} 人` : money(m.value)}
        badge={recruit && !i && m.value > 0 ? "招募王" : undefined}>
        <Bar n={m.value} goal={goal} gold={!recruit}/>
        <p>{(Math.floor(percent(m.value,goal)*10)/10)}%{m.value >= goal && " · 達標"}
          {recruit
            ? ` · 挑戰獎金 ${money(recruitBonus(m.value, t.recruit_bonus))} · 全年活動 ${m.year_score} 分`
            : ` · 目標 ${money(goal)}`}</p>
      </Row>)}
    </Board>
    {recruit && <section className={`card ${s.rewards}`}>
      <h2><Trophy size={19}/>Recruitment Challenge</h2>
      <RecruitBonusTable data={data}/>
      <p>現時用人手登記嘅招募人數顯示進度；合資格要新同事最少交 {t.recruit_min_policies} 張單。</p>
    </section>}
    {!recruit && <section className={`card ${s.rewards}`}>
      <h2><Trophy size={19}/>{t.challenge_year} 全年挑戰</h2>
      <div><b>Q1 VA Challenge · {money(t.q1_prize)}</b><p>首位完成 {money(t.q1)} FYC。首位以官方業績報告最先達標為準</p></div>
      <div><b>MDRT Challenge · {money(t.mdrt_prize)}</b><p>首位完成 {money(t.mdrt)} FYC。之前做過 MDRT 唔計{t.mdrt_prior.length ? `：${t.mdrt_prior.join("、")}` : ""}</p></div>
      <div><b>Recruitment Challenge · 最高 {money(28000)}</b><p>新入職同事最少交 {t.recruit_min_policies} 張單先計入</p></div>
      <RecruitBonusTable data={data}/>
    </section>}
    {!recruit && <Board title="MDRT Challenge 進度" empty={!data.members.length}
      caption={`首位完成 ${money(t.mdrt)} FYC 有 ${money(t.mdrt_prize)}。之前做過 MDRT 唔計。`}>
      {[...data.members].sort((a,b) => Number(a.mdrt_prior)-Number(b.mdrt_prior) || b.mdrt-a.mdrt).map((m,i) =>
        <Row key={m.username} rank={i+1} username={m.username} mine={me === m.username}
          value={money(m.mdrt)} badge={m.mdrt_prior ? "往績 MDRT · 不計" : m.mdrt >= t.mdrt ? "已達標" : undefined}>
          <Bar n={m.mdrt} goal={t.mdrt} gold/>
          <p>{m.mdrt_prior ? "之前做過 MDRT，唔計入首位" : `${Math.floor(percent(m.mdrt,t.mdrt))}% · 目標 ${money(t.mdrt)}`}</p>
        </Row>)}
    </Board>}
  </>;
}

function Ranking(props: View) {
  const [tab, setTab] = useState("每週挑戰");
  return <>
    <div className={s.tabs}>
      {["每週挑戰", "每月業績", "年度挑戰", "招募"].map(label =>
        <button key={label} aria-pressed={tab === label} onClick={() => setTab(label)}>{label}</button>)}
    </div>
    {tab === "每週挑戰" ? <Weekly {...props}/> : tab === "每月業績" ? <Monthly {...props}/> :
      <Goals {...props} recruit={tab === "招募"}/>}
  </>;
}

function LeaderTools({ data, saved }: { data: Data; saved: () => void }) {
  const [field, setField] = useState("team-sc");
  const [month, setMonth] = useState(data.today.slice(0,7));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState("");
  const report = data.previous.report;
  const sc = field === "team-sc";
  const cells = data.members.map(m => ({
    username: m.username,
    previous: field === "monthly" ? m.monthly[month] ?? 0 : field === "mdrt" ? m.mdrt : m.recruit,
  }));
  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    const year = Number(data.today.slice(0,4));
    const clear = (e.nativeEvent as SubmitEvent).submitter?.getAttribute("value") === "reset";
    const changes = cells.map((cell,i) => ({ ...cell, amount: Number(form.get(`cell${i}`)) }))
      .filter(c => c.amount !== c.previous);
    if (!sc && !changes.length) return setError("未有改動。");
    setBusy(true); setError("");
    try {
      if (sc) await api("/performance/team-sc", "PUT", {
        year, amount: clear ? null : Number(form.get("sc")), previous: data.manual ? data.team_sc : null,
      });
      else await api("/performance/members", "PUT", {
        year, field, month: field === "monthly" ? month : undefined, changes,
      });
      window.dispatchEvent(new Event("m2:refresh"));
      saved();
    } catch (err) { setError((err as Error).message); setBusy(false); }
  }
  return <section className={`card ${s.tools}`}>
    <details>
      <summary>編輯團隊數字</summary>
      <form onSubmit={save}>
        <fieldset disabled={busy}>
          <label>調整項目
            <select value={field} onChange={e => { setField(e.target.value); setError(""); }}>
              <option value="team-sc">Team SC（YTD）</option>
              <option value="mdrt">{data.targets.mdrt_year} MDRT 暫時進度</option>
              <option value="monthly">每月 Completion FYC</option>
              <option value="recruit">全年招募人數</option>
            </select>
          </label>
          {sc ? <>
            <p className="sub">成員 YTD 加總：{money(data.calculated ?? 0)}。手動設定會取代自動加總。</p>
            <label>Team SC（HK$）<input name="sc" type="number" min="0" step="0.01" required defaultValue={Math.max(0,data.team_sc)}/></label>
          </> : <>
            {field === "monthly" && <>
              <Month today={data.today} value={month} change={m => { setMonth(m); setError(""); }}/>
              <p className="sub">已匯入嘅 YTD 會優先採用，調整每月 FYC 唔會覆蓋 YTD。</p>
            </>}
            <div className={s.fields} key={`${field}-${month}`}>
              {cells.map((c,i) => <label key={c.username}>{c.username}
                <input name={`cell${i}`} required type="number" step={field === "recruit" ? "1" : "0.01"}
                  min={field === "monthly" ? undefined : 0} defaultValue={c.previous}/>
              </label>)}
            </div>
          </>}
          {error && <p role="alert">{error}</p>}
          <div className={s.actions}>
            <button className="btn" type="submit">{busy ? "儲存中…" : sc ? "儲存 Team SC" : "儲存改動"}</button>
            {sc && data.manual && <button className="lightBtn" value="reset" type="submit" formNoValidate>恢復自動加總</button>}
          </div>
        </fieldset>
      </form>
    </details>
    {report && <details>
      <summary>上週結算戰報</summary>
      <pre>{report}</pre>
      <button className="lightBtn" onClick={async () => {
        try { await navigator.clipboard.writeText(report); setCopied("已複製，可以貼去 WhatsApp。"); }
        catch { setCopied("請選取上面嘅戰報文字，手動複製。"); }
      }}><Copy size={16}/>複製戰報</button>
      <p role="status" className="sub">{copied}</p>
    </details>}
  </section>;
}

export default function Performance({ user, page }: Props) {
  const [data, setData] = useState<Data>();
  const [error, setError] = useState("");
  const [version, setVersion] = useState(0);
  const [saved, setSaved] = useState(false);
  useEffect(() => {
    let current = true;
    setData(undefined); setError("");
    api<Data>("/performance").then(result => { if (current) setData(result); })
      .catch(err => { if (current) setError(err.message); });
    return () => { current = false; };
  }, [user.username, user.role, page, version]);
  const dashboard = page === "dashboard";
  return <div className={`stack ${s.root}`}>
    <h1>{dashboard ? "團隊業績" : "龍虎榜"}</h1>
    {saved && dashboard && <p role="status" className={s.good}>已儲存團隊數字。</p>}
    {error ? <div className="notice" role="alert">{error}
      <button onClick={() => setVersion(v => v+1)}>重試</button>
    </div> : !data ? <p role="status">載入團隊數據中…</p> : dashboard ? <>
      <Summary data={data}/>
      {user.role === "Leader" && <LeaderTools data={data} saved={() => { setSaved(true); setVersion(v => v+1); }}/>}
      <MDRT data={data} me={user.username}/>
    </> : <Ranking data={data} me={user.username}/>}
  </div>;
}
